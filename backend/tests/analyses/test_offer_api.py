"""POST/GET /job-offers/{id}/analysis: run a match, store it, read the newest one."""

from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeAIProvider
from app.ai.prompts import OFFER_ANALYSIS_VERSION
from app.models import AiAnalysis, JobOffer, User
from app.models.enums import SourceKind
from tests.analyses.conftest import ANSWER, SCORE, add_resume, answer, offer_fields
from tests.conftest import UseProvider
from tests.helpers import auth_header, make_offer


def url(offer_id: int) -> str:
    return f'/job-offers/{offer_id}/analysis'


async def run(api: AsyncClient, token: str, offer_id: int, resume_id: int | None = None) -> Any:
    return await api.post(url(offer_id), json={'resume_id': resume_id}, headers=auth_header(token))


async def count_analyses(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(AiAnalysis)) or 0


@pytest.fixture
async def private_offer(db: AsyncSession, other: tuple[int, str]) -> JobOffer:
    """An offer only the other user can see."""
    other_id, _ = other
    offer = make_offer(
        'https://example.com/jobs/private', source=SourceKind.MANUAL, owner_id=other_id
    )
    db.add(offer)
    await db.flush()
    return offer


# --- running an analysis ----------------------------------------------------------------


async def test_run_stores_the_analysis_and_returns_it(
    api: AsyncClient, token: str, offer: JobOffer, provider: FakeAIProvider, db: AsyncSession
) -> None:
    response = await run(api, token, offer.id)

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body['job_offer_id'] == offer.id
    assert body['resume_id'] is None
    assert body['score'] == SCORE
    assert body['breakdown'] == {
        'required_skills': 30,
        'nice_to_have_skills': 0,
        'experience_level': 20,
        'location': 10,
        'employment_type': 5,
        'role_fit': 9,
    }
    assert body['summary'] == ANSWER['summary']
    assert body['reasons'] == ANSWER['reasons']
    assert body['red_flags'] == ['Unpaid 2-week trial']
    assert body['matched_skills'] == ['Python', 'FastAPI']
    assert body['missing_skills'] == ['PostgreSQL']
    assert (body['provider'], body['model']) == ('fake', 'fake')
    assert body['prompt_version'] == OFFER_ANALYSIS_VERSION
    assert body['created_at']

    row = await db.get(AiAnalysis, body['id'])
    assert row is not None
    assert row.score == SCORE
    assert row.prompt_version == OFFER_ANALYSIS_VERSION
    assert len(provider.calls) == 2  # step 1 reads the requirements, step 2 judges


async def test_an_empty_body_means_no_cv(
    api: AsyncClient, token: str, offer: JobOffer, provider: FakeAIProvider
) -> None:
    response = await api.post(url(offer.id), json={}, headers=auth_header(token))

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['resume_id'] is None
    assert '<resume>' not in provider.calls[1][1].content


async def test_the_model_reads_the_offer_from_the_database(
    api: AsyncClient, token: str, db: AsyncSession, provider: FakeAIProvider
) -> None:
    offer = make_offer(source=SourceKind.POSTED, **offer_fields(description='Unique text 42'))
    db.add(offer)
    await db.flush()

    await run(api, token, offer.id)

    user_message = provider.calls[0][1].content
    assert 'Title: Junior Python Developer' in user_message
    assert 'Unique text 42' in user_message


async def test_every_run_adds_a_row_and_get_returns_the_newest(
    api: AsyncClient, token: str, offer: JobOffer, use_provider: UseProvider, db: AsyncSession
) -> None:
    use_provider(FakeAIProvider(responses=[answer(summary='First'), answer(summary='Second')]))

    first = (await run(api, token, offer.id)).json()
    second = (await run(api, token, offer.id)).json()

    assert first['id'] != second['id']
    assert await count_analyses(db) == 2
    response = await api.get(url(offer.id), headers=auth_header(token))
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == second
    assert response.json()['summary'] == 'Second'


@pytest.mark.usefixtures('provider')
async def test_own_private_offer_can_be_analysed(
    api: AsyncClient,
    other: tuple[int, str],
    private_offer: JobOffer,
) -> None:
    _, other_token = other
    response = await run(api, other_token, private_offer.id)
    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.parametrize(
    'profile',
    [
        {'desired_position': 'Python developer'},  # a position is enough
        {},  # skills only (set below)
    ],
)
@pytest.mark.usefixtures('provider')
async def test_a_position_or_a_skill_is_enough(
    api: AsyncClient,
    access_token: str,
    offer: JobOffer,
    profile: dict[str, str],
) -> None:
    headers = auth_header(access_token)
    if profile:
        await api.put('/profile/me', json=profile, headers=headers)
    else:
        await api.put('/profile/me/skills', json={'skills': ['Python']}, headers=headers)

    assert (await run(api, access_token, offer.id)).status_code == status.HTTP_201_CREATED


# --- with a CV ------------------------------------------------------------------------------


async def test_run_with_a_cv_stores_it_and_shows_it_to_the_model(
    api: AsyncClient,
    token: str,
    registered_user_id: int,
    offer: JobOffer,
    provider: FakeAIProvider,
    db: AsyncSession,
) -> None:
    resume = await add_resume(db, registered_user_id)

    response = await run(api, token, offer.id, resume.id)

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['resume_id'] == resume.id
    assert '<resume>\nBuilt 3 FastAPI services\n</resume>' in provider.calls[1][1].content


async def test_another_users_cv_returns_404(
    api: AsyncClient,
    token: str,
    other: tuple[int, str],
    offer: JobOffer,
    provider: FakeAIProvider,
    db: AsyncSession,
) -> None:
    other_id, _ = other
    resume = await add_resume(db, other_id)

    response = await run(api, token, offer.id, resume.id)

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()['detail'] == 'CV not found'
    assert provider.calls == []
    assert await count_analyses(db) == 0


async def test_an_unknown_cv_returns_404(
    api: AsyncClient, token: str, offer: JobOffer, provider: FakeAIProvider
) -> None:
    response = await run(api, token, offer.id, 999_999)
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert provider.calls == []


@pytest.mark.usefixtures('provider')
async def test_deleting_the_cv_keeps_the_analysis_without_it(
    api: AsyncClient,
    token: str,
    registered_user_id: int,
    offer: JobOffer,
    db: AsyncSession,
) -> None:
    resume = await add_resume(db, registered_user_id)
    offer_id = offer.id  # read before expire_all: an expired attribute can't load in async
    await run(api, token, offer_id, resume.id)

    deleted = await api.delete(f'/resumes/{resume.id}', headers=auth_header(token))

    assert deleted.status_code == status.HTTP_204_NO_CONTENT
    db.expire_all()  # the database set resume_id to NULL, not the session
    response = await api.get(url(offer_id), headers=auth_header(token))
    assert response.status_code == status.HTTP_200_OK
    assert response.json()['resume_id'] is None
    assert await count_analyses(db) == 1


# --- offers the user can't see ------------------------------------------------------------


async def test_another_users_private_offer_returns_404(
    api: AsyncClient,
    token: str,
    private_offer: JobOffer,
    provider: FakeAIProvider,
    db: AsyncSession,
) -> None:
    response = await run(api, token, private_offer.id)

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()['detail'] == 'Job offer not found'
    assert provider.calls == []
    assert await count_analyses(db) == 0


async def test_get_of_another_users_private_offer_returns_404(
    api: AsyncClient, token: str, private_offer: JobOffer
) -> None:
    response = await api.get(url(private_offer.id), headers=auth_header(token))
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()['detail'] == 'Job offer not found'


async def test_an_unknown_offer_returns_404(
    api: AsyncClient, token: str, provider: FakeAIProvider
) -> None:
    assert (await run(api, token, 999_999)).status_code == status.HTTP_404_NOT_FOUND
    assert provider.calls == []


# --- reading ---------------------------------------------------------------------------------


async def test_get_before_any_run_returns_404(
    api: AsyncClient, token: str, offer: JobOffer
) -> None:
    response = await api.get(url(offer.id), headers=auth_header(token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()['detail'] == 'No analysis yet'


async def test_each_user_only_sees_their_own_analyses(
    api: AsyncClient,
    token: str,
    other: tuple[int, str],
    offer: JobOffer,
    use_provider: UseProvider,
) -> None:
    _, other_token = other
    use_provider(
        FakeAIProvider(responses=[answer(summary='Mine')] * 2 + [answer(summary='Theirs')])
    )
    await run(api, token, offer.id)

    assert (await api.get(url(offer.id), headers=auth_header(other_token))).status_code == 404

    await run(api, other_token, offer.id)
    mine = (await api.get(url(offer.id), headers=auth_header(token))).json()
    theirs = (await api.get(url(offer.id), headers=auth_header(other_token))).json()
    assert (mine['summary'], theirs['summary']) == ('Mine', 'Theirs')


# --- errors ------------------------------------------------------------------------------------


async def test_an_empty_profile_returns_422_before_calling_the_ai(
    api: AsyncClient, access_token: str, offer: JobOffer, provider: FakeAIProvider
) -> None:
    response = await run(api, access_token, offer.id)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert response.json()['detail'] == 'Fill your profile first: add a desired position or a skill'
    assert provider.calls == []


async def test_provider_down_returns_502_and_stores_nothing(
    api: AsyncClient, token: str, offer: JobOffer, use_provider: UseProvider, db: AsyncSession
) -> None:
    use_provider(FakeAIProvider(fail=True))

    response = await run(api, token, offer.id)

    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    assert await count_analyses(db) == 0


async def test_two_bad_answers_return_502(
    api: AsyncClient, token: str, offer: JobOffer, use_provider: UseProvider, db: AsyncSession
) -> None:
    fake = FakeAIProvider(responses=[answer(role_fit=50)])
    use_provider(fake)

    response = await run(api, token, offer.id)

    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    assert len(fake.calls) == 3  # step 1, then step 2 and its one retry
    assert await count_analyses(db) == 0


# --- what deletes analyses ----------------------------------------------------------------------


@pytest.mark.usefixtures('provider')
async def test_deleting_the_offer_deletes_its_analyses(
    api: AsyncClient,
    other: tuple[int, str],
    private_offer: JobOffer,
    db: AsyncSession,
) -> None:
    _, other_token = other
    await run(api, other_token, private_offer.id)

    response = await api.delete(f'/job-offers/{private_offer.id}', headers=auth_header(other_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert await count_analyses(db) == 0


@pytest.mark.usefixtures('provider')
async def test_deleting_the_user_deletes_their_analyses(
    api: AsyncClient,
    token: str,
    registered_user_id: int,
    offer: JobOffer,
    db: AsyncSession,
) -> None:
    await run(api, token, offer.id)

    user = await db.get(User, registered_user_id)
    assert user is not None
    await db.delete(user)
    await db.flush()

    assert await count_analyses(db) == 0
