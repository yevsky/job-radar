"""Unsaving an offer only you can see deletes it, with everything run on it."""

from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiAnalysis, Application, JobOffer
from app.models.enums import SourceKind
from tests.helpers import auth_header

URL = '/saved-jobs'


async def add_private(
    api: AsyncClient, token: str, url: str = 'https://example.com/jobs/kept'
) -> int:
    body = {'title': 'Kept from search', 'company_name': 'Codesky', 'url': url}
    response = await api.post('/job-offers', json=body, headers=auth_header(token))
    assert response.status_code == status.HTTP_201_CREATED
    return int(response.json()['id'])


async def save(api: AsyncClient, token: str, offer_id: int) -> None:
    response = await api.post(URL, json={'job_offer_id': offer_id}, headers=auth_header(token))
    assert response.status_code == status.HTTP_201_CREATED


async def run_analysis_and_summary(db: AsyncSession, offer_id: int, user_id: int) -> None:
    """What the user ran on the offer before unsaving it."""
    db.add(
        AiAnalysis(
            user_id=user_id,
            job_offer_id=offer_id,
            score=70,
            breakdown={'skills': 30},
            summary='Good match.',
            reasons=['Python'],
            red_flags=[],
            matched_skills=['Python'],
            missing_skills=[],
            provider='fake',
            model='fake',
            prompt_version='analysis-v2',
        )
    )
    offer = await db.get(JobOffer, offer_id)
    assert offer is not None
    offer.summary = {'overview': 'A backend role.'}
    await db.flush()


async def count(
    db: AsyncSession, model: type[AiAnalysis] | type[Application], offer_id: int
) -> int:
    return (
        await db.scalar(
            select(func.count()).select_from(model).where(model.job_offer_id == offer_id)
        )
        or 0
    )


async def test_unsaving_your_own_offer_deletes_it_and_what_was_run_on_it(
    api: AsyncClient, db: AsyncSession, access_token: str, registered_user_id: int
) -> None:
    offer_id = await add_private(api, access_token)
    await save(api, access_token, offer_id)
    await run_analysis_and_summary(db, offer_id, registered_user_id)

    response = await api.delete(f'{URL}/{offer_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    db.expire_all()
    assert await db.get(JobOffer, offer_id) is None
    assert await count(db, AiAnalysis, offer_id) == 0
    assert await count(db, Application, offer_id) == 0
    assert (await api.get('/job-offers/mine', headers=auth_header(access_token))).json() == []
    offer = await api.get(f'/job-offers/{offer_id}', headers=auth_header(access_token))
    assert offer.status_code == status.HTTP_404_NOT_FOUND


async def test_offer_kept_from_a_search_is_deleted_too(
    api: AsyncClient, db: AsyncSession, access_token: str
) -> None:
    offer_id = await add_private(api, access_token)
    offer = await db.get(JobOffer, offer_id)
    assert offer is not None
    offer.source = SourceKind.SEARCH
    await db.flush()
    await save(api, access_token, offer_id)

    await api.delete(f'{URL}/{offer_id}', headers=auth_header(access_token))

    db.expire_all()
    assert await db.get(JobOffer, offer_id) is None


async def test_unsaving_a_job_board_offer_keeps_the_offer(
    api: AsyncClient, db: AsyncSession, access_token: str, offer: JobOffer
) -> None:
    offer_id = offer.id  # read before expire_all: an expired attribute can't load in async
    await save(api, access_token, offer_id)

    response = await api.delete(f'{URL}/{offer_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    db.expire_all()
    assert await db.get(JobOffer, offer_id) is not None
    assert await count(db, Application, offer_id) == 0
    still_there = await api.get(f'/job-offers/{offer_id}', headers=auth_header(access_token))
    assert still_there.status_code == status.HTTP_200_OK


async def test_your_offer_you_applied_to_is_not_deleted(
    api: AsyncClient, db: AsyncSession, access_token: str
) -> None:
    offer_id = await add_private(api, access_token)
    body = {'job_offer_id': offer_id, 'status': 'applied'}
    await api.post('/applications', json=body, headers=auth_header(access_token))

    response = await api.delete(f'{URL}/{offer_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    db.expire_all()
    assert await db.get(JobOffer, offer_id) is not None


async def test_someone_elses_offer_cannot_be_unsaved(
    api: AsyncClient, db: AsyncSession, access_token: str, other_token: str
) -> None:
    offer_id = await add_private(api, other_token)
    await save(api, other_token, offer_id)

    response = await api.delete(f'{URL}/{offer_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    db.expire_all()
    assert await db.get(JobOffer, offer_id) is not None
