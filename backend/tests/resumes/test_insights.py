"""The CV's career snapshot: made on upload by a second AI call, and again on request."""

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeAIProvider
from app.models import Resume
from tests.conftest import UseProvider, register_and_login
from tests.helpers import auth_header
from tests.resumes.conftest import CV_TEXT, EXTRACTED, INSIGHTS, CvProvider, answer, upload


def insights_url(resume_id: int) -> str:
    return f'/resumes/{resume_id}/insights'


async def test_upload_stores_the_snapshot_next_to_what_the_ai_read(
    api: AsyncClient, access_token: str, provider: CvProvider, db: AsyncSession
) -> None:
    response = await upload(api, access_token)

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body['extracted'] == EXTRACTED
    assert body['insights'] == INSIGHTS
    assert body['insights_with'] == 'fake/fake'
    resume = await db.get(Resume, body['id'])
    assert resume is not None
    assert resume.insights == INSIGHTS
    assert len(provider.extract_calls()) == 1
    assert len(provider.insights_calls()) == 1


async def test_the_snapshot_is_made_after_the_extraction(
    api: AsyncClient, access_token: str, provider: CvProvider
) -> None:
    await upload(api, access_token)

    first, second = provider.calls
    assert provider.insights_calls() == [second]
    assert provider.extract_calls() == [first]


async def test_the_snapshot_gets_the_level_code_counted_as_facts(
    api: AsyncClient, access_token: str, provider: CvProvider
) -> None:
    await upload(api, access_token)

    [messages] = provider.insights_calls()
    user_text = messages[1].content
    assert 'Experience level: junior' in user_text
    assert 'Years of work in IT: 2' in user_text
    assert user_text.endswith(f'<resume>\n{CV_TEXT}\n</resume>')


async def test_without_extracted_data_the_facts_say_unknown(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    # The extraction answers no JSON twice (it fails); the snapshot still works
    fake = CvProvider(responses=['no json here'])
    use_provider(fake)

    body = (await upload(api, access_token)).json()

    assert body['extracted'] is None
    assert body['insights'] == INSIGHTS
    [messages] = fake.insights_calls()
    assert 'Experience level: unknown' in messages[1].content
    assert 'Years of work in IT: unknown' in messages[1].content


async def test_a_failed_snapshot_still_stores_the_cv(
    api: AsyncClient, access_token: str, use_provider: UseProvider, db: AsyncSession
) -> None:
    use_provider(CvProvider(responses=[answer()], insights='not json'))

    response = await upload(api, access_token)

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body['extracted'] == EXTRACTED
    assert body['insights'] is None
    assert body['insights_with'] is None
    assert await db.get(Resume, body['id']) is not None


async def test_the_snapshot_is_lenient_with_long_lists_and_text(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    noisy = {
        'summary': '  ' + 'x' * 900,
        'industries': ['A', 'a', '', 'B', 'C', 'D', 'E', 'F'],
        'roles': ['Junior Backend Developer', 42, '  '],
        'unknown_field': 'ignored',
    }
    use_provider(CvProvider(responses=[answer()], insights=answer(noisy)))

    insights = (await upload(api, access_token)).json()['insights']

    assert len(insights['summary']) == 800
    assert insights['industries'] == ['A', 'B', 'C', 'D', 'E']
    assert insights['roles'] == ['Junior Backend Developer']
    assert insights['expertise'] == []
    assert insights['advice'] is None


# --- making it again ---------------------------------------------------------------------


@pytest.fixture
async def resume_id(api: AsyncClient, access_token: str, use_provider: UseProvider) -> int:
    """A CV whose snapshot failed on upload."""
    use_provider(CvProvider(responses=[answer()], insights='not json'))
    return int((await upload(api, access_token)).json()['id'])


async def test_insights_again_stores_the_snapshot(
    api: AsyncClient, access_token: str, resume_id: int, use_provider: UseProvider
) -> None:
    fake = CvProvider(responses=[answer()])
    use_provider(fake)

    response = await api.post(insights_url(resume_id), headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['insights'] == INSIGHTS
    assert response.json()['extracted'] == EXTRACTED  # unchanged, not read again
    assert fake.extract_calls() == []
    assert len(fake.insights_calls()) == 1


async def test_insights_again_replaces_the_old_snapshot(
    api: AsyncClient, access_token: str, provider: CvProvider, use_provider: UseProvider
) -> None:
    del provider
    resume = (await upload(api, access_token)).json()
    use_provider(CvProvider(insights=answer({**INSIGHTS, 'roles': ['Python Developer']})))

    response = await api.post(insights_url(resume['id']), headers=auth_header(access_token))

    assert response.json()['insights']['roles'] == ['Python Developer']


async def test_insights_again_with_the_ai_down_returns_502(
    api: AsyncClient, access_token: str, resume_id: int, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider(fail=True))

    response = await api.post(insights_url(resume_id), headers=auth_header(access_token))

    assert response.status_code == status.HTTP_502_BAD_GATEWAY


async def test_insights_for_another_users_cv_returns_404(
    api: AsyncClient, resume_id: int, use_provider: UseProvider
) -> None:
    fake = CvProvider()
    use_provider(fake)
    _, other_token = await register_and_login(api, 'other@example.com')

    response = await api.post(insights_url(resume_id), headers=auth_header(other_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert fake.calls == []


async def test_the_list_shows_the_snapshot(
    api: AsyncClient, access_token: str, provider: CvProvider
) -> None:
    del provider
    await upload(api, access_token)

    [listed] = (await api.get('/resumes', headers=auth_header(access_token))).json()

    assert listed['insights'] == INSIGHTS
