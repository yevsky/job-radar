from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobOffer, Technology
from app.models.enums import SourceKind
from app.services.job_offer_import import import_offers
from tests.conftest import register_and_login
from tests.helpers import auth_header, make_offer

URL = '/job-offers'
LINK = 'https://example.com/jobs/1'


def offer_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        'title': 'Backend Developer',
        'company_name': 'Codesky',
        'url': LINK,
        'location': 'Wrocław',
        'employment_type': 'b2b',
        'experience_level': 'junior',
        'technologies': ['Python', 'FastAPI'],
    }
    body.update(overrides)
    return body


async def count_offers(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(JobOffer)) or 0


@pytest.fixture
async def other_token(api: AsyncClient) -> str:
    _, token = await register_and_login(api, 'other@example.com')
    return token


@pytest.fixture
async def public_offer(db: AsyncSession) -> JobOffer:
    """An offer found by search, visible to everyone."""
    offer = make_offer(LINK, title='Public title', source=SourceKind.SEARCH)
    db.add(offer)
    await db.flush()
    return offer


async def add(api: AsyncClient, token: str, **overrides: Any) -> dict[str, Any]:
    response = await api.post(URL, json=offer_body(**overrides), headers=auth_header(token))
    assert response.status_code == status.HTTP_201_CREATED
    return dict(response.json())


# --- POST /job-offers -----------------------------------------------------------------


async def test_user_adds_private_offer(
    api: AsyncClient, access_token: str, registered_user_id: int, db: AsyncSession
) -> None:
    body = await add(api, access_token)

    assert body['title'] == 'Backend Developer'
    assert body['url'] == LINK
    assert body['source'] == SourceKind.MANUAL
    assert body['is_active'] is True
    assert body['is_private'] is True
    assert body['last_seen_at'] is not None
    assert body['technologies'] == ['FastAPI', 'Python']
    offer = await db.get(JobOffer, body['id'])
    assert offer is not None
    assert offer.owner_id == registered_user_id


async def test_owner_sees_private_offer_in_my_offers_and_details(
    api: AsyncClient, access_token: str
) -> None:
    created = await add(api, access_token)

    mine = (await api.get(f'{URL}/mine', headers=auth_header(access_token))).json()
    details = await api.get(f'{URL}/{created["id"]}', headers=auth_header(access_token))

    assert [item['id'] for item in mine] == [created['id']]
    assert details.status_code == status.HTTP_200_OK
    assert details.json() == created


async def test_other_user_does_not_see_private_offer(
    api: AsyncClient, access_token: str, other_token: str
) -> None:
    created = await add(api, access_token)

    listed = (await api.get(URL, headers=auth_header(other_token))).json()
    details = await api.get(f'{URL}/{created["id"]}', headers=auth_header(other_token))

    assert listed['items'] == []
    assert listed['total'] == 0
    assert details.status_code == status.HTTP_404_NOT_FOUND
    assert details.json() == {'detail': 'Job offer not found'}


async def test_url_is_stored_normalized(api: AsyncClient, access_token: str) -> None:
    body = await add(
        api, access_token, url='https://WWW.Example.com/jobs/1/?utm_source=linkedin#apply'
    )

    assert body['url'] == LINK


@pytest.mark.parametrize(
    'same_link',
    [LINK, 'https://www.example.com/jobs/1/', 'https://example.com/jobs/1?utm_source=newsletter'],
)
async def test_same_link_twice_returns_own_offer_with_200(
    api: AsyncClient, access_token: str, db: AsyncSession, same_link: str
) -> None:
    first = await add(api, access_token)

    response = await api.post(
        URL, json=offer_body(url=same_link, title='Second try'), headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['id'] == first['id']
    assert response.json()['title'] == 'Backend Developer'
    assert await count_offers(db) == 1


async def test_known_public_link_returns_public_offer_unchanged(
    api: AsyncClient, access_token: str, db: AsyncSession, public_offer: JobOffer
) -> None:
    response = await api.post(
        URL, json=offer_body(title='Changed by a user'), headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body['id'] == public_offer.id
    assert body['title'] == 'Public title'
    assert body['source'] == SourceKind.SEARCH
    assert body['is_private'] is False
    assert await count_offers(db) == 1


async def test_two_users_get_their_own_copies_of_one_link(
    api: AsyncClient, access_token: str, other_token: str, db: AsyncSession
) -> None:
    mine = await add(api, access_token, title='My notes')
    theirs = await add(api, other_token, title='Their notes')

    assert mine['id'] != theirs['id']
    assert await count_offers(db) == 2
    my_offers = (await api.get(f'{URL}/mine', headers=auth_header(access_token))).json()
    assert [o['title'] for o in my_offers] == ['My notes']


async def test_job_board_lists_only_public_offers(
    api: AsyncClient, access_token: str, other_token: str, public_offer: JobOffer
) -> None:
    await add(api, access_token, url='https://example.com/jobs/mine')
    await add(api, other_token, url='https://example.com/jobs/theirs')

    listed = (await api.get(URL, headers=auth_header(access_token))).json()

    assert [item['id'] for item in listed['items']] == [public_offer.id]
    assert listed['total'] == 1


async def test_only_required_fields_are_enough(api: AsyncClient, access_token: str) -> None:
    body = {'title': 'Tester', 'company_name': 'Codesky', 'url': 'https://example.com/jobs/9'}

    response = await api.post(URL, json=body, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['location'] is None
    assert response.json()['technologies'] == []


@pytest.mark.parametrize(
    'changes',
    [
        {'title': None},
        {'title': '   '},
        {'company_name': None},
        {'url': 'not a url'},
        {'url': 'ftp://example.com/jobs/1'},
        {'employment_type': 'freelance'},
        {'title': 'x' * 201},
    ],
    ids=['no-title', 'blank-title', 'no-company', 'bad-url', 'ftp-url', 'bad-type', 'long-title'],
)
async def test_invalid_offer_returns_422(
    api: AsyncClient, access_token: str, db: AsyncSession, changes: dict[str, Any]
) -> None:
    body = {key: value for key, value in offer_body(**changes).items() if value is not None}

    response = await api.post(URL, json=body, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert await count_offers(db) == 0


# --- import never touches private offers ----------------------------------------------


async def test_import_creates_public_offer_next_to_private_copy(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    private = await add(api, access_token, title='My notes')

    report = await import_offers(
        db, [{'title': 'Imported', 'company_name': 'Codesky', 'url': LINK}], SourceKind.MANUAL
    )

    assert report.created == 1
    assert report.updated == 0
    private_offer = await db.get(JobOffer, private['id'])
    assert private_offer is not None
    assert private_offer.title == 'My notes'
    public = await db.scalar(select(JobOffer).where(JobOffer.owner_id.is_(None)))
    assert public is not None
    assert public.title == 'Imported'


async def test_after_import_the_public_offer_is_returned(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    await add(api, access_token, title='My notes')
    await import_offers(
        db, [{'title': 'Imported', 'company_name': 'Codesky', 'url': LINK}], SourceKind.MANUAL
    )

    response = await api.post(URL, json=offer_body(), headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['title'] == 'Imported'


# --- DELETE /job-offers/{id} ----------------------------------------------------------


async def test_owner_deletes_private_offer(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    db.add(Technology(name='Python'))
    await db.flush()
    created = await add(api, access_token, technologies=['Python'])

    response = await api.delete(f'{URL}/{created["id"]}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert response.content == b''
    details = await api.get(f'{URL}/{created["id"]}', headers=auth_header(access_token))
    assert details.status_code == status.HTTP_404_NOT_FOUND
    assert await db.scalar(select(Technology).where(Technology.name == 'Python')) is not None


async def test_user_cannot_delete_public_offer(
    api: AsyncClient, access_token: str, db: AsyncSession, public_offer: JobOffer
) -> None:
    response = await api.delete(f'{URL}/{public_offer.id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json() == {'detail': 'You can only delete offers you added yourself'}
    assert await count_offers(db) == 1


async def test_user_cannot_delete_someone_elses_offer(
    api: AsyncClient, access_token: str, other_token: str, db: AsyncSession
) -> None:
    created = await add(api, other_token)

    response = await api.delete(f'{URL}/{created["id"]}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert await count_offers(db) == 1


async def test_delete_unknown_offer_returns_404(api: AsyncClient, access_token: str) -> None:
    response = await api.delete(f'{URL}/999999', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
