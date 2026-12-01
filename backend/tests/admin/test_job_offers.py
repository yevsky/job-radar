from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobOffer, Technology
from tests.helpers import auth_header, make_offer

ADMIN_OFFERS = '/admin/job-offers'


@pytest.fixture
async def offer(db: AsyncSession) -> JobOffer:
    offer = make_offer('https://example.com/jobs/1', technologies=[Technology(name='Python')])
    db.add(offer)
    await db.flush()
    return offer


async def listed_ids(api: AsyncClient, token: str) -> list[int]:
    body = (await api.get('/job-offers', headers=auth_header(token))).json()
    return [item['id'] for item in body['items']]


async def count(db: AsyncSession, table: Any) -> int:
    return await db.scalar(select(func.count()).select_from(table)) or 0


# --- PATCH /admin/job-offers/{id} ---


async def test_admin_hides_offer(api: AsyncClient, admin_token: str, offer: JobOffer) -> None:
    response = await api.patch(
        f'{ADMIN_OFFERS}/{offer.id}', json={'is_active': False}, headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['id'] == offer.id
    assert response.json()['is_active'] is False
    assert await listed_ids(api, admin_token) == []


async def test_hidden_offer_can_still_be_opened_by_id(
    api: AsyncClient, admin_token: str, offer: JobOffer
) -> None:
    await api.patch(
        f'{ADMIN_OFFERS}/{offer.id}', json={'is_active': False}, headers=auth_header(admin_token)
    )

    response = await api.get(f'/job-offers/{offer.id}', headers=auth_header(admin_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['is_active'] is False


async def test_admin_shows_hidden_offer_again(
    api: AsyncClient, admin_token: str, offer: JobOffer
) -> None:
    headers = auth_header(admin_token)
    await api.patch(f'{ADMIN_OFFERS}/{offer.id}', json={'is_active': False}, headers=headers)

    response = await api.patch(
        f'{ADMIN_OFFERS}/{offer.id}', json={'is_active': True}, headers=headers
    )

    assert response.json()['is_active'] is True
    assert await listed_ids(api, admin_token) == [offer.id]


async def test_patch_unknown_offer_returns_404(api: AsyncClient, admin_token: str) -> None:
    response = await api.patch(
        f'{ADMIN_OFFERS}/999999', json={'is_active': False}, headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()['detail'] == 'Job offer not found'


@pytest.mark.parametrize('body', [{}, {'is_active': 'maybe'}, {'is_active': None}])
async def test_patch_with_invalid_body_returns_422(
    api: AsyncClient, admin_token: str, offer: JobOffer, body: dict[str, object]
) -> None:
    response = await api.patch(
        f'{ADMIN_OFFERS}/{offer.id}', json=body, headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- DELETE /admin/job-offers/{id} ---


async def test_admin_deletes_offer(
    api: AsyncClient, admin_token: str, offer: JobOffer, db: AsyncSession
) -> None:
    offer_id = offer.id

    response = await api.delete(f'{ADMIN_OFFERS}/{offer_id}', headers=auth_header(admin_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert response.content == b''
    assert await count(db, JobOffer) == 0
    details = await api.get(f'/job-offers/{offer_id}', headers=auth_header(admin_token))
    assert details.status_code == status.HTTP_404_NOT_FOUND


async def test_delete_unknown_offer_returns_404(api: AsyncClient, admin_token: str) -> None:
    response = await api.delete(f'{ADMIN_OFFERS}/999999', headers=auth_header(admin_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND


# --- private offers are off limits ---


async def test_admin_cannot_touch_a_private_offer(
    api: AsyncClient, admin_token: str, access_token: str, db: AsyncSession
) -> None:
    created = (
        await api.post(
            '/job-offers',
            json={'title': 'Mine', 'company_name': 'Codesky', 'url': 'https://example.com/mine'},
            headers=auth_header(access_token),
        )
    ).json()

    hide = await api.patch(
        f'{ADMIN_OFFERS}/{created["id"]}',
        json={'is_active': False},
        headers=auth_header(admin_token),
    )
    delete = await api.delete(f'{ADMIN_OFFERS}/{created["id"]}', headers=auth_header(admin_token))

    assert hide.status_code == status.HTTP_404_NOT_FOUND
    assert delete.status_code == status.HTTP_404_NOT_FOUND
    assert await count(db, JobOffer) == 1
