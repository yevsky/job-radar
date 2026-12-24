import httpx
from pydantic import ValidationError

from app.core.levels import guess_level
from app.models.enums import EmploymentType
from app.schemas.job_offer import JobOfferImport
from app.schemas.search import SearchQuery, SourceFeature
from app.search_sources.base import SearchSource, SearchSourceError, SourcePage

BASE_URL = 'https://api.thejobsapi.com/v1'


def to_offer(row: object, country: str) -> JobOfferImport | None:
    """Keep only locations in the requested market. The app filters cities after merging."""
    if not isinstance(row, dict) or row.get('country', country) != country:
        return None
    places = row.get('locations')
    if not isinstance(places, list):
        return None
    labels = [
        p['label']
        for p in places
        if isinstance(p, dict) and p.get('country') == country and isinstance(p.get('label'), str)
    ]
    if not labels:
        return None
    location = ', '.join(labels)
    if row.get('remote') is True:
        location = f'{location[:90]} (remote)'
    description = row.get('description_text')
    if not isinstance(description, str):
        description = None
    types = row.get('employment_types')
    try:
        return JobOfferImport.model_validate(
            {
                'title': row.get('title'),
                'company_name': row.get('organization'),
                'url': row.get('url'),
                'location': location[:100],
                'employment_type': next((t for t in EmploymentType if t.name in types), None)
                if isinstance(types, list)
                else None,
                'experience_level': guess_level(str(row.get('title') or ''), description),
                'description': description[:20_000] if description else None,
                'deadline': row.get('valid_through'),
            }
        )
    except ValidationError:
        return None


class TheJobsApiSource(SearchSource):
    """One bounded request per search. The API uses cursors, not numbered pages."""

    features = frozenset({SourceFeature.COUNTRY})

    def __init__(self, api_key: str | None = None, client: httpx.AsyncClient | None = None) -> None:
        self.name = 'thejobsapi' if api_key else 'thejobsapi_sample'
        self.api_key = api_key
        self.client = client or httpx.AsyncClient(timeout=15)

    async def search(self, query: SearchQuery, limit: int) -> SourcePage:
        if query.page != 1:
            return SourcePage()
        country = query.country.upper()
        params = {'title': (query.position or '').strip(), 'limit': str(min(100, limit))}
        headers = {}
        path = '/demo/jobs'
        if self.api_key:
            if country not in {'US', 'CA', 'GB', 'DE', 'AU'}:
                raise SearchSourceError('The Jobs API supports US, CA, GB, DE and AU.')
            path = '/jobs'
            params.update(country=country, description='text')
            headers['Authorization'] = f'Bearer {self.api_key}'
        elif country != 'US':
            raise SearchSourceError('Select United States for The Jobs API sample.')
        try:
            response = await self.client.get(BASE_URL + path, params=params, headers=headers)
            response.raise_for_status()
            jobs = response.json()['jobs']
        except httpx.HTTPStatusError as err:
            raise SearchSourceError(f'The Jobs API answered {err.response.status_code}') from err
        except httpx.HTTPError as err:
            raise SearchSourceError('The Jobs API could not be reached') from err
        except (ValueError, KeyError, TypeError) as err:
            raise SearchSourceError('Invalid response from The Jobs API') from err
        if not isinstance(jobs, list):
            raise SearchSourceError('The Jobs API did not return a jobs list.')
        rows = jobs[: min(100, limit)]
        offers = [offer for row in rows if (offer := to_offer(row, country)) is not None]
        return SourcePage(offers=offers, skipped=len(rows) - len(offers))

    async def test(self) -> bool:
        try:
            await self.search(SearchQuery(country='us', position='engineer'), 1)
        except SearchSourceError:
            return False
        return True
