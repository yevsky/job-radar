import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeAIProvider
from app.models import Resume
from app.services.resume import MAX_RESUME_BYTES, MAX_RESUMES_PER_USER
from tests.conftest import UseProvider, register_and_login
from tests.helpers import auth_header
from tests.resumes.conftest import CV_TEXT, EXTRACTED, CvProvider, answer, upload
from tests.resumes.pdf import make_pdf


async def count_resumes(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(Resume)) or 0


@pytest.fixture
async def other_token(api: AsyncClient) -> str:
    _, token = await register_and_login(api, 'other@example.com')
    return token


async def test_upload_stores_the_text_and_what_the_ai_read(
    api: AsyncClient, access_token: str, provider: CvProvider, db: AsyncSession
) -> None:
    response = await upload(api, access_token)

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body['label'] == 'Backend CV'
    assert body['file_name'] == 'anna-cv.pdf'
    assert body['extracted'] == EXTRACTED
    assert body['extracted_with'] == 'fake/fake'
    assert body['applied_to_profile_at'] is None
    assert 'text' not in body  # the list stays small; GET /resumes/{id} has it
    resume = await db.get(Resume, body['id'])
    assert resume is not None
    assert resume.text == CV_TEXT
    assert len(provider.extract_calls()) == 1


async def test_the_ai_gets_the_cv_inside_the_untrusted_block(
    api: AsyncClient, access_token: str, provider: CvProvider
) -> None:
    await upload(api, access_token)

    [messages] = provider.extract_calls()
    assert messages[1].content == f'<resume>\n{CV_TEXT}\n</resume>'


async def test_nothing_goes_into_the_profile_on_upload(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await upload(api, access_token)

    profile = (await api.get('/profile/me', headers=auth_header(access_token))).json()
    assert profile['skills'] == []
    assert profile['desired_position'] is None


async def test_ai_down_still_stores_the_cv_without_extracted_data(
    api: AsyncClient, access_token: str, use_provider: UseProvider, db: AsyncSession
) -> None:
    use_provider(FakeAIProvider(fail=True))

    response = await upload(api, access_token)

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['extracted'] is None
    assert response.json()['extracted_with'] is None
    assert await count_resumes(db) == 1


async def test_bad_ai_answers_still_store_the_cv(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider(responses=['I cannot read CVs.']))

    response = await upload(api, access_token)

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['extracted'] is None


async def test_extract_again_after_a_failure(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider(fail=True))
    resume_id = (await upload(api, access_token)).json()['id']
    use_provider(FakeAIProvider(responses=[answer()]))

    response = await api.post(f'/resumes/{resume_id}/extract', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['extracted'] == EXTRACTED


async def test_extract_again_with_the_ai_down_returns_502_and_keeps_the_old_data(
    api: AsyncClient, access_token: str, provider: FakeAIProvider, use_provider: UseProvider
) -> None:
    del provider
    resume_id = (await upload(api, access_token)).json()['id']
    use_provider(FakeAIProvider(fail=True))

    response = await api.post(f'/resumes/{resume_id}/extract', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    details = (await api.get(f'/resumes/{resume_id}', headers=auth_header(access_token))).json()
    assert details['extracted'] == EXTRACTED


@pytest.mark.parametrize(
    ('content', 'content_type', 'message'),
    [
        (b'Hello', 'text/plain', 'not a PDF'),
        (b'Hello, not really a PDF', 'application/pdf', 'not a PDF'),  # lies about its type
        (b'%PDF-1.4 garbage', 'application/pdf', 'could not be read'),
        (make_pdf(), 'application/pdf', 'no text'),
        (b'%PDF' + b'0' * MAX_RESUME_BYTES, 'application/pdf', 'larger than 5 MB'),
    ],
    ids=['text-file', 'fake-pdf', 'broken', 'scanned', 'too-big'],
)
async def test_bad_files_return_422_and_call_no_ai(
    api: AsyncClient,
    access_token: str,
    provider: FakeAIProvider,
    db: AsyncSession,
    content: bytes,
    content_type: str,
    message: str,
) -> None:
    response = await upload(api, access_token, content=content, content_type=content_type)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert message in response.json()['detail']
    assert provider.calls == []
    assert await count_resumes(db) == 0


@pytest.mark.parametrize('label', ['', '   ', 'x' * 101])
async def test_label_is_required_and_short(
    api: AsyncClient, access_token: str, provider: FakeAIProvider, label: str
) -> None:
    del provider
    response = await upload(api, access_token, label=label)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_same_label_twice_returns_409(
    api: AsyncClient, access_token: str, provider: CvProvider, db: AsyncSession
) -> None:
    await upload(api, access_token)

    response = await upload(api, access_token, label=' Backend CV ')

    assert response.status_code == status.HTTP_409_CONFLICT
    assert len(provider.calls) == 2  # the first upload's extraction and snapshot only
    assert await count_resumes(db) == 1


async def test_two_users_can_use_the_same_label(
    api: AsyncClient, access_token: str, other_token: str, provider: FakeAIProvider
) -> None:
    del provider
    assert (await upload(api, access_token)).status_code == status.HTTP_201_CREATED
    assert (await upload(api, other_token)).status_code == status.HTTP_201_CREATED


async def test_at_most_ten_cvs(
    api: AsyncClient, access_token: str, provider: FakeAIProvider, db: AsyncSession
) -> None:
    del provider
    for number in range(MAX_RESUMES_PER_USER):
        assert (await upload(api, access_token, label=f'CV {number}')).status_code == 201

    response = await upload(api, access_token, label='One more')

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert 'at most 10' in response.json()['detail']
    assert await count_resumes(db) == MAX_RESUMES_PER_USER


async def test_list_shows_only_my_cvs_newest_first(
    api: AsyncClient, access_token: str, other_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await upload(api, access_token, label='Backend CV')
    await upload(api, access_token, label='Data CV')
    await upload(api, other_token, label='Their CV')

    response = await api.get('/resumes', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert [resume['label'] for resume in response.json()] == ['Data CV', 'Backend CV']


async def test_details_include_the_text(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = (await upload(api, access_token)).json()['id']

    response = await api.get(f'/resumes/{resume_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['text'] == CV_TEXT


async def test_another_users_cv_is_not_found(
    api: AsyncClient, access_token: str, other_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = (await upload(api, access_token)).json()['id']
    headers = auth_header(other_token)

    assert (await api.get(f'/resumes/{resume_id}', headers=headers)).status_code == 404
    assert (await api.post(f'/resumes/{resume_id}/extract', headers=headers)).status_code == 404
    assert (
        await api.post(f'/resumes/{resume_id}/apply', json={}, headers=headers)
    ).status_code == 404
    assert (await api.delete(f'/resumes/{resume_id}', headers=headers)).status_code == 404
    assert (await api.get('/resumes/999999', headers=auth_header(access_token))).status_code == 404


async def test_delete_my_cv(
    api: AsyncClient, access_token: str, provider: FakeAIProvider, db: AsyncSession
) -> None:
    del provider
    resume_id = (await upload(api, access_token)).json()['id']

    response = await api.delete(f'/resumes/{resume_id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert await count_resumes(db) == 0


async def test_a_latex_cv_of_a_student_reads_wroclaw_and_junior(
    api: AsyncClient, access_token: str, use_provider: UseProvider, db: AsyncSession
) -> None:
    """The two bugs from a real CV: 'Wroc/suppresslaw' in the text, and 'senior' for 8 months."""
    student = {**EXTRACTED, 'experience_level': 'senior', 'experience_years': 0.75}
    use_provider(FakeAIProvider(responses=[answer(student)]))
    pdf = make_pdf('Computer Engineering student\nWroc\x01law, Poland', tex_font=True)

    body = (await upload(api, access_token, content=pdf)).json()

    resume = await db.get(Resume, body['id'])
    assert resume is not None
    assert 'Wrocław, Poland' in resume.text
    assert body['extracted']['experience_level'] == 'junior'
