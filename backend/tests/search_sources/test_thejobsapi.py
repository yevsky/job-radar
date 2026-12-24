import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.models.enums import EmploymentType
from app.schemas.search import SearchQuery
from app.search_sources.base import SearchSourceError
from app.search_sources.registry import build_sources
from app.search_sources.thejobsapi import TheJobsApiSource

QUERY = SearchQuery(position='Engineer', country='us', locations=['Austin'])


async def test_sample_is_keyless_and_drops_wrong_country_and_broken_rows() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == '/v1/demo/jobs'
        assert dict(request.url.params) == {'title': 'Engineer', 'limit': '10'}
        assert 'authorization' not in request.headers
        row = {
            'url': 'https://example.invalid/job',
            'organization': 'Example',
            'title': 'Engineer',
            'locations': [{'country': 'US', 'label': 'Austin, TX'}],
            'employment_types': ['FULL_TIME'],
            'remote': True,
        }
        return httpx.Response(200, json={'jobs': [row, {**row, 'country': 'GB'}, None]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        page = await TheJobsApiSource(client=client).search(QUERY, 10)
    assert page.skipped == 2
    assert page.offers[0].location == 'Austin, TX (remote)'
    assert page.offers[0].employment_type == EmploymentType.FULL_TIME


async def test_key_is_used_only_for_supported_account_searches_on_page_one() -> None:
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={'jobs': []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        source = TheJobsApiSource('test', client)
        with pytest.raises(SearchSourceError):
            await source.search(SearchQuery(country='pl'), 10)
        with pytest.raises(SearchSourceError):
            await TheJobsApiSource(client=client).search(SearchQuery(country='gb'), 10)
        await source.search(SearchQuery(page=2, country='gb'), 10)
        await source.search(SearchQuery(position='Analyst', country='gb'), 999)
    [request] = requests
    assert request.url.path == '/v1/jobs'
    assert request.url.params['limit'] == '100'
    assert request.url.params['country'] == 'GB'
    assert request.headers['authorization'] == 'Bearer test'


def test_registry_requires_a_key_only_for_account_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, 'thejobsapi_key', SecretStr(' '))
    assert build_sources(['thejobsapi_sample'])[0].name == 'thejobsapi_sample'
    with pytest.raises(ValueError, match='THEJOBSAPI_KEY'):
        build_sources(['thejobsapi'])


@pytest.mark.parametrize('status', [401, 402, 403, 429, 503])
async def test_errors_never_include_response_text(status: int) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(status, text='private'))
    async with httpx.AsyncClient(transport=transport) as client:
        source = TheJobsApiSource('test', client)
        with pytest.raises(SearchSourceError, match=f'^The Jobs API answered {status}$'):
            await source.search(QUERY, 10)
        assert not await source.test()
