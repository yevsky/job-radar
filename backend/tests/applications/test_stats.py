from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobOffer
from app.models.enums import ApplicationStatus as S
from app.services.application import stats
from tests.applications.history import track
from tests.helpers import auth_header, make_offer

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)  # a Wednesday


def ago(days: int) -> datetime:
    return NOW - timedelta(days=days)


@pytest.fixture
async def history(db: AsyncSession, registered_user_id: int) -> int:
    """Five applications with different fates, plus one offer that is only saved."""
    fates: list[list[tuple[S, datetime]]] = [
        [
            (S.APPLIED, ago(20)),
            (S.SCREENING, ago(15)),
            (S.INTERVIEW, ago(10)),
            (S.ACCEPTED, ago(2)),
        ],
        [(S.APPLIED, ago(20)), (S.SCREENING, ago(14)), (S.REJECTED, ago(12))],
        [(S.APPLIED, ago(9)), (S.REJECTED, ago(5))],
        [(S.SAVED, ago(12)), (S.APPLIED, ago(8)), (S.INTERVIEW, ago(3))],
        [(S.APPLIED, ago(60)), (S.OFFER, ago(40)), (S.DECLINED, ago(38))],
        [(S.SAVED, ago(1))],
    ]
    for i, steps in enumerate(fates):
        offer = make_offer(f'https://example.com/jobs/{i}')
        db.add(offer)
        await db.flush()
        await track(db, registered_user_id, offer, steps)
    return registered_user_id


async def test_funnel_counts_how_far_applications_got(db: AsyncSession, history: int) -> None:
    result = await stats(db, history, '30d', now=NOW)

    assert [(f.stage, f.reached) for f in result.funnel] == [
        ('applied', 4),
        ('screening', 3),  # the accepted one passed screening too
        ('interview', 2),
        ('offer', 1),
        ('accepted', 1),
    ]


async def test_all_time_includes_old_applications(db: AsyncSession, history: int) -> None:
    result = await stats(db, history, 'all', now=NOW)

    assert result.funnel[0].reached == 5
    assert result.funnel[3].reached == 2  # plus the offer declined 38 days ago


async def test_outcomes_say_where_stopped_applications_are_now(
    db: AsyncSession, history: int
) -> None:
    result = await stats(db, history, '30d', now=NOW)

    assert {(o.stage, o.status, o.count) for o in result.outcomes} == {
        ('applied', 'rejected', 1),
        ('screening', 'rejected', 1),
        ('interview', 'interview', 1),
    }


async def test_weekly_counts_saved_and_applied(db: AsyncSession, history: int) -> None:
    result = await stats(db, history, '30d', now=NOW)

    weeks = {w.week_start: (w.saved, w.applied) for w in result.weekly}
    assert all(start.weekday() == 0 for start in weeks)
    assert weeks[date(2026, 11, 16)] == (1, 0)  # saved yesterday
    assert weeks[date(2026, 11, 9)] == (0, 2)  # applied 9 and 8 days ago
    assert weeks[date(2026, 11, 2)] == (1, 0)  # saved 12 days ago
    assert weeks[date(2026, 10, 26)] == (0, 2)  # applied 20 days ago, twice
    assert sum(applied for _, applied in weeks.values()) == 4


async def test_weekly_counts_first_replies(db: AsyncSession, history: int) -> None:
    result = await stats(db, history, '30d', now=NOW)

    weeks = {w.week_start: w.replied for w in result.weekly}
    assert weeks[date(2026, 11, 2)] == 2  # screening 15 and 14 days ago
    assert weeks[date(2026, 11, 9)] == 2  # rejected 5 days ago, interview 3 days ago
    assert weeks[date(2026, 11, 16)] == 0


async def test_replied_counts_good_and_bad_answers(db: AsyncSession, history: int) -> None:
    assert (await stats(db, history, '30d', now=NOW)).replied == 4  # 3 moved on, 1 rejected
    assert (await stats(db, history, 'all', now=NOW)).replied == 5  # plus the old offer


async def test_silence_and_own_steps_are_not_replies(
    db: AsyncSession, registered_user_id: int
) -> None:
    fates: list[list[tuple[S, datetime]]] = [
        [(S.APPLIED, ago(12))],  # no answer yet
        [(S.APPLIED, ago(10)), (S.DECLINED, ago(2))],  # the user withdrew
        [(S.SAVED, ago(9))],  # never sent
        [(S.APPLIED, ago(6)), (S.REJECTED, ago(4)), (S.REJECTED, ago(1))],  # counted once
    ]
    for i, steps in enumerate(fates):
        offer = make_offer(f'https://example.com/quiet/{i}')
        db.add(offer)
        await db.flush()
        await track(db, registered_user_id, offer, steps)

    result = await stats(db, registered_user_id, '30d', now=NOW)

    assert result.replied == 1
    assert sum(w.replied for w in result.weekly) == 1


async def test_empty_history(db: AsyncSession, registered_user_id: int) -> None:
    result = await stats(db, registered_user_id, 'all', now=NOW)

    assert [f.reached for f in result.funnel] == [0, 0, 0, 0, 0]
    assert result.outcomes == []
    assert result.weekly == []
    assert result.replied == 0


async def test_stats_endpoint(api: AsyncClient, access_token: str, offer: JobOffer) -> None:
    await api.post(
        '/applications', json={'job_offer_id': offer.id}, headers=auth_header(access_token)
    )

    response = await api.get(
        '/applications/stats', params={'range': '90d'}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body['range'] == '90d'
    assert body['funnel'][0] == {'stage': 'applied', 'reached': 1}
    assert body['weekly'][-1]['applied'] == 1
    assert body['weekly'][-1]['replied'] == 0
    assert body['replied'] == 0


async def test_stats_with_unknown_range_returns_422(api: AsyncClient, access_token: str) -> None:
    response = await api.get(
        '/applications/stats', params={'range': '7d'}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
