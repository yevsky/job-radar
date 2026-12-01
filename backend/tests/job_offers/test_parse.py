import json
from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeAIProvider
from app.models import JobOffer
from tests.conftest import UseProvider
from tests.helpers import auth_header

URL = '/job-offers/parse'
POSTING = (
    'Junior Python Developer - Codesky (Wrocław, hybrid). B2B, 9 000 - 12 000 PLN net. '
    'Python, FastAPI, PostgreSQL, Docker. Nice to have: React. Apply by 15 December 2026.'
)
ANSWER = {
    'title': 'Junior Python Developer',
    'company_name': 'Codesky',
    'location': 'Wrocław',
    'experience_level': 'junior',
    'employment_type': 'b2b',
    'deadline': '2026-12-15',
    'technologies': ['Python', 'FastAPI', 'PostgreSQL', 'Docker', 'React'],
}


def fake(*answers: dict[str, Any] | str) -> FakeAIProvider:
    return FakeAIProvider(
        responses=[a if isinstance(a, str) else json.dumps(a, ensure_ascii=False) for a in answers]
    )


async def parse(api: AsyncClient, token: str, **body: Any) -> Any:
    return await api.post(URL, json={'text': POSTING, **body}, headers=auth_header(token))


async def count_offers(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(JobOffer)) or 0


async def test_posting_is_parsed_into_a_draft_and_nothing_is_saved(
    api: AsyncClient, access_token: str, use_provider: UseProvider, db: AsyncSession
) -> None:
    use_provider(fake(ANSWER))

    response = await parse(api, access_token, url='https://justjoin.it/job-offer/codesky-python')

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        **ANSWER,
        'url': 'https://justjoin.it/job-offer/codesky-python',
        'description': POSTING,
        'parsed_with': 'fake/fake',
    }
    assert await count_offers(db) == 0


async def test_link_is_optional(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(fake(ANSWER))

    assert (await parse(api, access_token)).json()['url'] is None


async def test_a_link_in_the_posting_fills_the_url(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(fake(ANSWER))
    text = f'{POSTING}\nApply here: https://codesky.pl/careers/junior-python.'

    response = await parse(api, access_token, text=text)

    body = response.json()
    assert body['url'] == 'https://codesky.pl/careers/junior-python'
    assert body['description'] == text


async def test_the_given_link_wins_over_one_in_the_posting(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(fake(ANSWER))

    response = await parse(
        api,
        access_token,
        text=f'{POSTING} More: https://codesky.pl/about',
        url='https://justjoin.it/job-offer/codesky-python',
    )

    assert response.json()['url'] == 'https://justjoin.it/job-offer/codesky-python'


async def test_the_model_gets_the_posting_inside_the_untrusted_block(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    provider = fake(ANSWER)
    use_provider(provider)

    await parse(api, access_token)

    [messages] = provider.calls
    assert messages[1].content == f'<job_posting>\n{POSTING}\n</job_posting>'


async def test_unknown_values_from_the_model_become_null(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(
        fake(
            {
                **ANSWER,
                'experience_level': 'expert',
                'employment_type': 'freelance',
                'deadline': 'ASAP',
            }
        )
    )

    response = await parse(api, access_token)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert (body['experience_level'], body['employment_type'], body['deadline']) == (None,) * 3
    assert body['title'] == 'Junior Python Developer'


async def test_a_bad_first_answer_is_retried(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    provider = fake({'company_name': 'Codesky'}, ANSWER)  # first one has no title
    use_provider(provider)

    response = await parse(api, access_token)

    assert response.status_code == status.HTTP_200_OK
    assert len(provider.calls) == 2


async def test_two_bad_answers_return_502(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(fake('Sorry, I cannot help with that.'))

    response = await parse(api, access_token)

    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    assert "didn't answer" in response.json()['detail']


async def test_provider_down_returns_502(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider(fail=True))

    response = await parse(api, access_token)

    assert response.status_code == status.HTTP_502_BAD_GATEWAY


@pytest.mark.parametrize(
    'body',
    [
        {'text': ''},
        {'text': ' ' * 100},  # only spaces: empty after trimming
        {'text': 'Python dev'},  # too short to be a posting
        {'text': 'x' * 20_001},
        {'text': POSTING, 'url': 'not a link'},
        {},
    ],
    ids=['empty', 'spaces', 'short', 'long', 'bad-url', 'missing'],
)
async def test_bad_request_returns_422_and_calls_no_ai(
    api: AsyncClient, access_token: str, use_provider: UseProvider, body: dict[str, Any]
) -> None:
    provider = fake(ANSWER)
    use_provider(provider)

    response = await api.post(URL, json=body, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert provider.calls == []


async def test_draft_can_be_saved_as_it_is_once_the_company_is_known(
    api: AsyncClient, access_token: str, use_provider: UseProvider
) -> None:
    use_provider(fake(ANSWER))
    draft = (
        await parse(api, access_token, url='https://justjoin.it/job-offer/codesky-python')
    ).json()

    fields = {key: value for key, value in draft.items() if key != 'parsed_with'}
    response = await api.post('/job-offers', json=fields, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_201_CREATED
    saved = response.json()
    assert saved['deadline'].startswith('2026-12-15')
    assert saved['is_private'] is True
    assert saved['employment_type'] == 'b2b'
