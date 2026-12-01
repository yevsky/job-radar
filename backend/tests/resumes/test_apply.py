from typing import Any

from fastapi import status
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeAIProvider
from app.models import Resume
from tests.helpers import auth_header
from tests.resumes.conftest import upload


async def apply(api: AsyncClient, token: str, resume_id: int, body: dict[str, Any]) -> Any:
    return await api.post(f'/resumes/{resume_id}/apply', json=body, headers=auth_header(token))


async def profile(api: AsyncClient, token: str) -> dict[str, Any]:
    return dict((await api.get('/profile/me', headers=auth_header(token))).json())


async def fill_profile(api: AsyncClient, token: str) -> None:
    """A profile the user typed by hand."""
    headers = auth_header(token)
    await api.put(
        '/profile/me',
        json={'desired_position': 'Data analyst'},
        headers=headers,
    )
    await api.put('/profile/me/skills', json={'skills': ['SQL', 'python']}, headers=headers)
    await api.put('/profile/me/locations', json={'locations': ['Warsaw']}, headers=headers)
    await api.put(
        '/profile/me/employment-types', json={'employment_types': ['b2b']}, headers=headers
    )


async def cv_id(api: AsyncClient, token: str) -> int:
    return int((await upload(api, token)).json()['id'])


async def test_everything_is_applied_to_an_empty_profile(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = await cv_id(api, access_token)
    body = {
        'desired_position': 'Python developer',
        'experience_level': 'junior',
        'skills': ['Python', 'FastAPI'],
        'locations': ['Wroclaw'],
        'employment_types': ['full_time'],
    }

    response = await apply(api, access_token, resume_id, body)

    assert response.status_code == status.HTTP_200_OK
    result = response.json()
    assert result['desired_position'] == 'Python developer'
    assert result['experience_level'] == 'junior'
    assert sorted(result['skills']) == ['FastAPI', 'Python']
    assert result['preferred_locations'] == ['Wroclaw']
    assert result['preferred_employment_types'] == ['full_time']
    stored = await profile(api, access_token)
    assert stored['desired_position'] == 'Python developer'
    assert sorted(stored['skills']) == ['FastAPI', 'Python']


async def test_only_the_sent_fields_change(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)
    resume_id = await cv_id(api, access_token)

    result = (await apply(api, access_token, resume_id, {'experience_level': 'junior'})).json()

    assert result['experience_level'] == 'junior'
    assert result['desired_position'] == 'Data analyst'
    assert sorted(result['skills']) == ['SQL', 'python']
    assert result['preferred_locations'] == ['Warsaw']


async def test_lists_are_merged_without_duplicates(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)
    resume_id = await cv_id(api, access_token)

    result = (
        await apply(
            api,
            access_token,
            resume_id,
            {
                'skills': ['Python', 'FastAPI', 'fastapi'],  # 'python' is already there
                'locations': ['warsaw', 'Remote'],
                'employment_types': ['b2b', 'full_time'],
            },
        )
    ).json()

    assert sorted(result['skills']) == ['FastAPI', 'SQL', 'python']  # the user's spelling stays
    assert result['preferred_locations'] == ['Warsaw', 'Remote']
    assert sorted(result['preferred_employment_types']) == ['b2b', 'full_time']


async def test_position_is_replaced_and_can_be_cleared(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)
    resume_id = await cv_id(api, access_token)

    replaced = await apply(api, access_token, resume_id, {'desired_position': 'Python developer'})
    cleared = await apply(api, access_token, resume_id, {'desired_position': None})

    assert replaced.json()['desired_position'] == 'Python developer'
    assert cleared.json()['desired_position'] is None


async def test_going_over_the_skill_limit_returns_422_and_changes_nothing(
    api: AsyncClient, access_token: str, provider: FakeAIProvider, db: AsyncSession
) -> None:
    del provider
    await fill_profile(api, access_token)  # 2 skills
    resume_id = await cv_id(api, access_token)
    before = await profile(api, access_token)

    response = await apply(
        api,
        access_token,
        resume_id,
        {'desired_position': 'Python developer', 'skills': [f'Skill {n}' for n in range(49)]},
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert 'skills' in response.json()['detail']
    after = await profile(api, access_token)
    assert after['desired_position'] == before['desired_position']  # not even this changed
    assert sorted(after['skills']) == sorted(before['skills'])
    resume = await db.get(Resume, resume_id)
    assert resume is not None
    assert resume.applied_to_profile_at is None


async def test_going_over_the_location_limit_returns_422(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)  # 1 location
    resume_id = await cv_id(api, access_token)

    response = await apply(
        api, access_token, resume_id, {'locations': [f'City {n}' for n in range(10)]}
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_applying_records_when(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = await cv_id(api, access_token)

    await apply(api, access_token, resume_id, {'skills': ['Python']})

    details = (await api.get(f'/resumes/{resume_id}', headers=auth_header(access_token))).json()
    assert details['applied_to_profile_at'] is not None


async def test_summary_from_the_frontend_is_ignored(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = await cv_id(api, access_token)

    response = await apply(
        api, access_token, resume_id, {'summary': 'Junior dev', 'skills': ['Go']}
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['skills'] == ['Go']
    assert 'Junior dev' not in response.text


async def test_invalid_values_return_422(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = await cv_id(api, access_token)

    for body in (
        {'experience_level': 'expert'},
        {'employment_types': ['freelance']},
        {'skills': ['x' * 51]},
        {'desired_position': 'p' * 121},
    ):
        assert (await apply(api, access_token, resume_id, body)).status_code == 422


async def test_replace_mode_keeps_only_the_cvs_skills(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)  # SQL, python
    resume_id = await cv_id(api, access_token)

    response = await apply(
        api,
        access_token,
        resume_id,
        {'skills': ['Python', 'FastAPI', 'fastapi'], 'skills_mode': 'replace'},
    )

    assert response.status_code == status.HTTP_200_OK
    # SQL is gone; 'python' keeps the spelling the technologies table already has
    assert sorted(response.json()['skills']) == ['FastAPI', 'python']
    assert sorted((await profile(api, access_token))['skills']) == ['FastAPI', 'python']


async def test_replace_mode_leaves_the_other_lists_merged(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)  # Warsaw, b2b
    resume_id = await cv_id(api, access_token)

    result = (
        await apply(
            api,
            access_token,
            resume_id,
            {'skills': ['Go'], 'locations': ['Wroclaw'], 'skills_mode': 'replace'},
        )
    ).json()

    assert result['skills'] == ['Go']
    assert result['preferred_locations'] == ['Warsaw', 'Wroclaw']


async def test_replace_mode_without_skills_changes_no_skills(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    await fill_profile(api, access_token)
    resume_id = await cv_id(api, access_token)

    result = (
        await apply(
            api, access_token, resume_id, {'desired_position': 'Go dev', 'skills_mode': 'replace'}
        )
    ).json()

    assert sorted(result['skills']) == ['SQL', 'python']


async def test_replace_mode_still_checks_the_limit(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    """Replacing with 51 skills fails like adding would: nothing changes."""
    del provider
    await fill_profile(api, access_token)
    resume_id = await cv_id(api, access_token)

    response = await apply(
        api,
        access_token,
        resume_id,
        {'skills': [f'Skill {n}' for n in range(51)], 'skills_mode': 'replace'},
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert sorted((await profile(api, access_token))['skills']) == ['SQL', 'python']


async def test_unknown_skills_mode_returns_422(
    api: AsyncClient, access_token: str, provider: FakeAIProvider
) -> None:
    del provider
    resume_id = await cv_id(api, access_token)
    response = await apply(api, access_token, resume_id, {'skills': ['Go'], 'skills_mode': 'swap'})
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
