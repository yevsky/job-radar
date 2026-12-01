"""POST /search/analysis: match a search result without storing anything."""

from typing import Any

from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeAIProvider
from app.ai.prompts import OFFER_ANALYSIS_VERSION
from app.models import AiAnalysis, JobOffer
from tests.analyses.conftest import ANSWER, SCORE, add_resume
from tests.conftest import UseProvider
from tests.helpers import auth_header

URL = '/search/analysis'

RESULT: dict[str, Any] = {
    'title': 'Junior Python Developer',
    'company_name': 'Codesky',
    'url': 'https://example.com/jobs/found',
    'location': 'Wroclaw',
    'experience_level': 'junior',
    'employment_type': 'b2b',
    'description': 'Required: Python, FastAPI, PostgreSQL. Nice to have: Docker.',
    'found_via': 'tavily',
}


async def analyse(api: AsyncClient, token: str, resume_id: int | None = None, **result: Any) -> Any:
    body = {'result': {**RESULT, **result}, 'resume_id': resume_id}
    return await api.post(URL, json=body, headers=auth_header(token))


async def count(db: AsyncSession, model: type[AiAnalysis] | type[JobOffer]) -> int:
    return await db.scalar(select(func.count()).select_from(model)) or 0


async def test_returns_the_analysis_and_stores_nothing(
    api: AsyncClient, token: str, provider: FakeAIProvider, db: AsyncSession
) -> None:
    response = await analyse(api, token)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body['score'] == SCORE
    assert body['matched_skills'] == ['Python', 'FastAPI']
    assert body['missing_skills'] == ['PostgreSQL']
    assert body['summary'] == ANSWER['summary']
    assert body['prompt_version'] == OFFER_ANALYSIS_VERSION
    assert 'id' not in body
    assert 'created_at' not in body
    assert await count(db, AiAnalysis) == 0
    assert await count(db, JobOffer) == 0  # the result isn't saved as an offer either
    assert 'Required: Python, FastAPI, PostgreSQL' in provider.calls[1][1].content


async def test_the_result_must_be_a_valid_search_result(
    api: AsyncClient, token: str, provider: FakeAIProvider
) -> None:
    body = {'result': {**RESULT, 'url': 'not a link'}}
    response = await api.post(URL, json=body, headers=auth_header(token))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert provider.calls == []


async def test_a_cv_goes_to_the_model(
    api: AsyncClient,
    token: str,
    registered_user_id: int,
    provider: FakeAIProvider,
    db: AsyncSession,
) -> None:
    resume = await add_resume(db, registered_user_id)

    response = await analyse(api, token, resume.id)

    assert response.status_code == status.HTTP_200_OK
    assert '<resume>\nBuilt 3 FastAPI services\n</resume>' in provider.calls[1][1].content


async def test_another_users_cv_returns_404(
    api: AsyncClient,
    token: str,
    other: tuple[int, str],
    provider: FakeAIProvider,
    db: AsyncSession,
) -> None:
    other_id, _ = other
    resume = await add_resume(db, other_id)

    response = await analyse(api, token, resume.id)

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()['detail'] == 'CV not found'
    assert provider.calls == []


async def test_an_empty_profile_returns_422(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    response = await analyse(api, access_token)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert response.json()['detail'] == 'Fill your profile first: add a desired position or a skill'
    assert provider.calls == []


async def test_provider_down_returns_502(
    api: AsyncClient, token: str, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider(fail=True))
    assert (await analyse(api, token)).status_code == status.HTTP_502_BAD_GATEWAY
