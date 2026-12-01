"""An admin's on/off switches for search sources, on top of each user's own choice."""

from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_search_sources
from app.main import app
from app.models import SearchRun, SearchSourceSwitch
from app.schemas.job_offer import JobOfferImport
from app.search_sources.fake import FakeSearchSource
from tests.helpers import auth_header

ADMIN_URL = '/admin/search-sources'
FORM = {'position': 'Python developer'}


def result(path: str) -> JobOfferImport:
    return JobOfferImport.model_validate(
        {'title': 'Python Developer', 'company_name': 'Codesky', 'url': f'https://a.pl/{path}'}
    )


@pytest.fixture(autouse=True)
def two_sources(api: AsyncClient) -> None:
    """The server has two sources, 'tavily' and 'jsearch' (fakes)."""
    del api  # requested only for its cleanup of app.dependency_overrides
    sources = [
        FakeSearchSource(name='tavily', results=[result('t1')]),
        FakeSearchSource(name='jsearch', results=[result('j1')]),
    ]
    app.dependency_overrides[get_search_sources] = lambda: sources


async def switch(api: AsyncClient, token: str, name: str, enabled: bool) -> Any:
    return await api.put(
        f'{ADMIN_URL}/{name}', json={'enabled': enabled}, headers=auth_header(token)
    )


async def search(api: AsyncClient, token: str) -> Any:
    return await api.post('/search', json=FORM, headers=auth_header(token))


async def found_via(api: AsyncClient, token: str) -> list[str]:
    response = await search(api, token)
    assert response.status_code == status.HTTP_200_OK, response.text
    return [r['found_via'] for r in response.json()['results']]


# the admin side


async def test_every_source_starts_switched_on(api: AsyncClient, admin_token: str) -> None:
    body = (await api.get(ADMIN_URL, headers=auth_header(admin_token))).json()

    assert [(s['name'], s['enabled'], s['ok']) for s in body] == [
        ('tavily', True, None),  # no check asked, so no real API call
        ('jsearch', True, None),
    ]


async def test_admin_switches_a_source_off(api: AsyncClient, admin_token: str) -> None:
    response = await switch(api, admin_token, 'jsearch', False)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['enabled'] is False
    assert response.json()['updated_at'] is not None
    listed = (await api.get(ADMIN_URL, headers=auth_header(admin_token))).json()
    assert {s['name']: s['enabled'] for s in listed} == {'tavily': True, 'jsearch': False}


async def test_switch_remembers_who_flipped_it(
    api: AsyncClient, admin_token: str, db: AsyncSession
) -> None:
    await switch(api, admin_token, 'tavily', False)

    me = (await api.get('/auth/me', headers=auth_header(admin_token))).json()
    row = await db.get(SearchSourceSwitch, 'tavily')
    assert row is not None
    assert row.updated_by_id == me['id']


async def test_switching_an_unknown_source_returns_404(api: AsyncClient, admin_token: str) -> None:
    response = await switch(api, admin_token, 'google', False)

    assert response.status_code == status.HTTP_404_NOT_FOUND


# what users get


async def test_switched_off_source_is_left_out_of_every_search(
    api: AsyncClient, admin_token: str, access_token: str
) -> None:
    await switch(api, admin_token, 'jsearch', False)

    assert await found_via(api, access_token) == ['tavily']


async def test_switching_it_on_again_brings_it_back(
    api: AsyncClient, admin_token: str, access_token: str
) -> None:
    await switch(api, admin_token, 'jsearch', False)
    await switch(api, admin_token, 'jsearch', True)

    assert await found_via(api, access_token) == ['tavily', 'jsearch']


async def test_user_sees_which_sources_are_switched_off(
    api: AsyncClient, admin_token: str, access_token: str
) -> None:
    await switch(api, admin_token, 'tavily', False)

    body = (await api.get('/search/sources', headers=auth_header(access_token))).json()

    assert body['available'] == ['jsearch']
    assert body['turned_off'] == ['tavily']


async def test_users_own_choice_is_kept_while_a_source_is_off(
    api: AsyncClient, admin_token: str, access_token: str
) -> None:
    """A user who chose only JSearch gets the other sources while JSearch is off, and only
    JSearch again once it is back on. Their saved choice never changes."""
    await api.put(
        '/search/sources', json={'sources': ['jsearch']}, headers=auth_header(access_token)
    )
    await switch(api, admin_token, 'jsearch', False)

    assert await found_via(api, access_token) == ['tavily']
    chosen = (await api.get('/search/sources', headers=auth_header(access_token))).json()['chosen']
    assert chosen == ['jsearch']

    await switch(api, admin_token, 'jsearch', True)
    assert await found_via(api, access_token) == ['jsearch']


async def test_user_cannot_choose_a_switched_off_source(
    api: AsyncClient, admin_token: str, access_token: str
) -> None:
    await switch(api, admin_token, 'jsearch', False)

    response = await api.put(
        '/search/sources', json={'sources': ['jsearch']}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_with_every_source_off_search_returns_503_and_costs_nothing(
    api: AsyncClient, admin_token: str, access_token: str, db: AsyncSession
) -> None:
    await switch(api, admin_token, 'tavily', False)
    await switch(api, admin_token, 'jsearch', False)

    response = await search(api, access_token)

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert await db.scalar(select(func.count()).select_from(SearchRun)) == 0
