"""The search asks all sources at the same time, not one after another."""

import asyncio

from app.schemas.job_offer import JobOfferImport
from app.schemas.search import SearchQuery
from app.search_sources.base import SearchSource, SearchSourceError, SourcePage
from app.services.search import collect_results

QUERY = SearchQuery(position='Python developer')


def offer(number: int) -> JobOfferImport:
    return JobOfferImport(
        title=f'Python Developer {number}',
        company_name='Codesky',
        url=f'https://example.com/jobs/{number}',  # type: ignore[arg-type]
    )


class WaitsForOther(SearchSource):
    """Answers only after the other source has started.

    Asked one after another, the first one would wait forever (the test times out).
    Asked at the same time, both start, so both answer.
    """

    def __init__(self, name: str, started: asyncio.Event, other: asyncio.Event) -> None:
        self.name = name
        self.started = started
        self.other = other

    async def search(self, query: SearchQuery, limit: int) -> SourcePage:
        del query, limit
        self.started.set()
        await self.other.wait()
        return SourcePage(offers=[offer(1 if self.name == 'first' else 2)])

    async def test(self) -> bool:
        return True


class Fails(SearchSource):
    name = 'broken'

    async def search(self, query: SearchQuery, limit: int) -> SourcePage:
        del query, limit
        raise SearchSourceError('down')

    async def test(self) -> bool:
        return False


async def test_sources_are_asked_at_the_same_time() -> None:
    first_started, second_started = asyncio.Event(), asyncio.Event()
    sources: list[SearchSource] = [
        WaitsForOther('first', first_started, second_started),
        WaitsForOther('second', second_started, first_started),
    ]

    found = await asyncio.wait_for(collect_results(QUERY, sources, 10), timeout=2)

    # merged in the sources' order, whichever answered first
    assert [r.found_via for r in found.results] == ['first', 'second']


async def test_a_failing_source_does_not_stop_the_others_running_with_it() -> None:
    first_started, second_started = asyncio.Event(), asyncio.Event()
    sources: list[SearchSource] = [
        WaitsForOther('first', first_started, second_started),
        Fails(),
        WaitsForOther('second', second_started, first_started),
    ]

    found = await asyncio.wait_for(collect_results(QUERY, sources, 10), timeout=2)

    assert [r.found_via for r in found.results] == ['first', 'second']
    assert [e.source for e in found.errors] == ['broken']
