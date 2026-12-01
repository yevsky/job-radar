import pytest
from fastapi import status
from httpx import AsyncClient

from app.dependencies import get_search_sources
from app.main import app
from app.schemas.job_offer import JobOfferImport
from app.schemas.search import SourceFeature
from app.search_sources.fake import FakeSearchSource
from tests.conftest import register_and_login
from tests.helpers import auth_header

URL = '/search/sources'
FORM = {'position': 'Python developer'}


def result(path: str) -> JobOfferImport:
    return JobOfferImport.model_validate(
        {'title': 'Python Developer', 'company_name': 'Codesky', 'url': f'https://a.pl/{path}'}
    )


@pytest.fixture(autouse=True)
def two_sources(api: AsyncClient) -> None:
    """Every test here runs with two enabled sources, 'tavily' and 'jsearch' (fakes)."""
    del api  # requested only for its cleanup of app.dependency_overrides
    sources = [
        FakeSearchSource(name='tavily', results=[result('t1')]),
        FakeSearchSource(name='jsearch', results=[result('j1')]),
    ]
    app.dependency_overrides[get_search_sources] = lambda: sources


async def choose(api: AsyncClient, token: str, sources: object) -> tuple[int, dict[str, object]]:
    response = await api.put(URL, json={'sources': sources}, headers=auth_header(token))
    return response.status_code, response.json()


async def found_via(api: AsyncClient, token: str) -> list[str]:
    response = await api.post('/search', json=FORM, headers=auth_header(token))
    assert response.status_code == status.HTTP_200_OK, response.text
    return [r['found_via'] for r in response.json()['results']]


async def test_by_default_all_sources_are_available_and_nothing_is_chosen(
    api: AsyncClient, access_token: str
) -> None:
    response = await api.get(URL, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        'available': ['tavily', 'jsearch'],
        'chosen': None,
        'features': {'tavily': [], 'jsearch': []},  # fakes use no filter
        'turned_off': [],
    }


async def test_by_default_a_search_asks_every_source(api: AsyncClient, access_token: str) -> None:
    assert await found_via(api, access_token) == ['tavily', 'jsearch']


async def test_choosing_one_source_is_saved(api: AsyncClient, access_token: str) -> None:
    code, body = await choose(api, access_token, ['jsearch'])

    assert code == status.HTTP_200_OK
    assert body['available'] == ['tavily', 'jsearch']
    assert body['chosen'] == ['jsearch']
    assert (await api.get(URL, headers=auth_header(access_token))).json()['chosen'] == ['jsearch']


async def test_a_search_asks_only_the_chosen_source(api: AsyncClient, access_token: str) -> None:
    await choose(api, access_token, ['jsearch'])

    assert await found_via(api, access_token) == ['jsearch']


async def test_sources_are_asked_in_the_apps_order_and_repeats_are_dropped(
    api: AsyncClient, access_token: str
) -> None:
    _, body = await choose(api, access_token, ['jsearch', 'tavily', 'jsearch'])

    assert body['chosen'] == ['jsearch', 'tavily']
    assert await found_via(api, access_token) == ['tavily', 'jsearch']


async def test_null_goes_back_to_all_sources(api: AsyncClient, access_token: str) -> None:
    await choose(api, access_token, ['jsearch'])

    code, body = await choose(api, access_token, None)

    assert code == status.HTTP_200_OK
    assert body['chosen'] is None
    assert await found_via(api, access_token) == ['tavily', 'jsearch']


async def test_unknown_source_returns_422_and_keeps_the_choice(
    api: AsyncClient, access_token: str
) -> None:
    await choose(api, access_token, ['jsearch'])

    code, body = await choose(api, access_token, ['tavily', 'google'])

    assert code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert body['detail'] == 'Unknown search source: google'
    assert (await api.get(URL, headers=auth_header(access_token))).json()['chosen'] == ['jsearch']


@pytest.mark.parametrize('sources', [[], [''], ['x' * 51]])
async def test_empty_list_or_bad_name_returns_422(
    api: AsyncClient, access_token: str, sources: list[str]
) -> None:
    code, _ = await choose(api, access_token, sources)

    assert code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_choice_is_per_user(api: AsyncClient, access_token: str) -> None:
    _, other_token = await register_and_login(api, 'other@example.com')
    await choose(api, access_token, ['jsearch'])

    assert await found_via(api, other_token) == ['tavily', 'jsearch']


async def test_chosen_source_turned_off_falls_back_to_all(
    api: AsyncClient, access_token: str
) -> None:
    await choose(api, access_token, ['jsearch'])
    app.dependency_overrides[get_search_sources] = lambda: [
        FakeSearchSource(name='tavily', results=[result('t1')])
    ]  # the admin turned JSearch off

    assert await found_via(api, access_token) == ['tavily']


async def test_features_say_which_filters_each_source_uses(
    api: AsyncClient, access_token: str
) -> None:
    jsearch = FakeSearchSource(name='jsearch')
    jsearch.features = frozenset({SourceFeature.COUNTRY, SourceFeature.PAGES})
    app.dependency_overrides[get_search_sources] = lambda: [jsearch]

    body = (await api.get(URL, headers=auth_header(access_token))).json()

    assert body['features'] == {'jsearch': ['country', 'pages']}
