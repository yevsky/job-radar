from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobOffer
from app.models.enums import SourceKind
from tests.conftest import register_and_login
from tests.helpers import auth_header, make_offer

URL = '/search/results'
LINK = 'https://example.com/jobs/1'


def result_body(**overrides: Any) -> dict[str, Any]:
    """A search result as POST /search returns it, sent back to keep it."""
    body: dict[str, Any] = {
        'title': 'Python Developer',
        'company_name': 'Codesky',
        'url': LINK,
        'location': 'Remote',
        'technologies': ['Python', 'FastAPI'],
        'found_via': 'tavily',
    }
    body.update(overrides)
    return body


async def save(api: AsyncClient, token: str, **overrides: Any) -> Any:
    return await api.post(URL, json=result_body(**overrides), headers=auth_header(token))


async def count_offers(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(JobOffer)) or 0


async def listed_ids(api: AsyncClient, token: str) -> list[int]:
    """The user's own offers, as the My offers page lists them."""
    response = await api.get('/job-offers/mine', headers=auth_header(token))
    return [item['id'] for item in response.json()]


@pytest.fixture
async def other_token(api: AsyncClient) -> str:
    _, token = await register_and_login(api, 'other@example.com')
    return token


async def test_saved_result_is_a_private_search_offer(
    api: AsyncClient, access_token: str, registered_user_id: int, db: AsyncSession
) -> None:
    response = await save(api, access_token)

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body['title'] == 'Python Developer'
    assert body['source'] == SourceKind.SEARCH
    assert body['found_via'] == 'tavily'
    assert body['is_private'] is True
    assert body['technologies'] == ['FastAPI', 'Python']
    offer = await db.get(JobOffer, body['id'])
    assert offer is not None
    assert offer.owner_id == registered_user_id


async def test_saved_result_shows_up_in_the_users_offers(
    api: AsyncClient, access_token: str
) -> None:
    offer_id = (await save(api, access_token)).json()['id']

    assert offer_id in await listed_ids(api, access_token)
    details = await api.get(f'/job-offers/{offer_id}', headers=auth_header(access_token))
    assert details.status_code == status.HTTP_200_OK
    assert details.json()['found_via'] == 'tavily'


async def test_another_user_does_not_see_a_saved_result(
    api: AsyncClient, access_token: str, other_token: str
) -> None:
    offer_id = (await save(api, access_token)).json()['id']

    assert offer_id not in await listed_ids(api, other_token)
    details = await api.get(f'/job-offers/{offer_id}', headers=auth_header(other_token))
    assert details.status_code == status.HTTP_404_NOT_FOUND


async def test_saving_the_same_result_twice_returns_the_same_offer(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    first = await save(api, access_token)
    second = await save(api, access_token, url='https://www.example.com/jobs/1/?utm_source=x')

    assert first.status_code == status.HTTP_201_CREATED
    assert second.status_code == status.HTTP_200_OK
    assert second.json()['id'] == first.json()['id']
    assert await count_offers(db) == 1


async def test_two_users_saving_one_result_get_their_own_copies(
    api: AsyncClient, access_token: str, other_token: str, db: AsyncSession
) -> None:
    mine = (await save(api, access_token)).json()['id']
    theirs = (await save(api, other_token)).json()['id']

    assert mine != theirs
    assert await count_offers(db) == 2


async def test_result_already_public_returns_the_public_offer(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    public = make_offer(LINK, title='Public title', source=SourceKind.POSTED)
    db.add(public)
    await db.flush()

    response = await save(api, access_token)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body['id'] == public.id
    assert body['title'] == 'Public title'
    assert body['is_private'] is False
    assert body['found_via'] is None
    assert await count_offers(db) == 1


async def test_result_the_user_already_added_by_hand_is_not_changed(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    added = (
        await api.post(
            '/job-offers', json=result_body(found_via=None), headers=auth_header(access_token)
        )
    ).json()

    response = await save(api, access_token)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['id'] == added['id']
    assert response.json()['source'] == SourceKind.MANUAL
    assert await count_offers(db) == 1


async def test_offer_added_by_hand_is_still_manual(api: AsyncClient, access_token: str) -> None:
    body = {key: value for key, value in result_body().items() if key != 'found_via'}

    response = await api.post('/job-offers', json=body, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['source'] == SourceKind.MANUAL
    assert response.json()['found_via'] is None


async def test_user_can_delete_a_saved_result(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    offer_id = (await save(api, access_token)).json()['id']

    response = await api.delete(f'/job-offers/{offer_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert await count_offers(db) == 0


@pytest.mark.parametrize('found_via', [None, '', 'x' * 51])
async def test_found_via_is_required_and_short(
    api: AsyncClient, access_token: str, db: AsyncSession, found_via: str | None
) -> None:
    response = await save(api, access_token, found_via=found_via)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert await count_offers(db) == 0


async def test_saving_a_result_does_not_use_a_search(api: AsyncClient, access_token: str) -> None:
    await save(api, access_token)

    usage = (await api.get('/search/usage', headers=auth_header(access_token))).json()
    assert usage['used_today'] == 0
