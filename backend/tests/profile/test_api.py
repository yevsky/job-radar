import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Technology, UserProfile
from tests.conftest import register_and_login
from tests.helpers import PASSWORD, USER_EMAIL, auth_header

FULL_PROFILE = {
    'experience_level': 'junior',
    'desired_position': 'backend developer',
}
LOCATIONS_URL = '/profile/me/locations'
EMPLOYMENT_TYPES_URL = '/profile/me/employment-types'
SKILLS_URL = '/profile/me/skills'
EMPTY_PROFILE: dict[str, None | list[str]] = {
    'experience_level': None,
    'desired_position': None,
    'preferred_locations': [],
    'preferred_employment_types': [],
    'skills': [],
}


async def test_get_profile_for_new_user_returns_empty_profile(
    api: AsyncClient, access_token: str
) -> None:
    response = await api.get('/profile/me', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == EMPTY_PROFILE


async def test_put_then_get_returns_saved_profile(api: AsyncClient, access_token: str) -> None:
    put_response = await api.put(
        '/profile/me', json=FULL_PROFILE, headers=auth_header(access_token)
    )
    get_response = await api.get('/profile/me', headers=auth_header(access_token))

    assert put_response.status_code == status.HTTP_200_OK
    assert get_response.status_code == status.HTTP_200_OK
    for body in (put_response.json(), get_response.json()):
        for field, value in FULL_PROFILE.items():
            assert body[field] == value


async def test_second_put_updates_existing_profile(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    await api.put('/profile/me', json=FULL_PROFILE, headers=auth_header(access_token))
    response = await api.put(
        '/profile/me',
        json={**FULL_PROFILE, 'desired_position': 'Changed'},
        headers=auth_header(access_token),
    )

    assert response.json()['desired_position'] == 'Changed'
    assert len((await db.scalars(select(UserProfile))).all()) == 1


async def test_put_replaces_whole_profile(api: AsyncClient, access_token: str) -> None:
    await api.put('/profile/me', json=FULL_PROFILE, headers=auth_header(access_token))
    response = await api.put(
        '/profile/me', json={'desired_position': 'Data analyst'}, headers=auth_header(access_token)
    )

    body = response.json()
    assert body['desired_position'] == 'Data analyst'
    assert body['experience_level'] is None


async def test_put_trims_whitespace(api: AsyncClient, access_token: str) -> None:
    response = await api.put(
        '/profile/me', json={'desired_position': '  QA  '}, headers=auth_header(access_token)
    )

    assert response.json()['desired_position'] == 'QA'


@pytest.mark.parametrize(
    'payload',
    [
        {'experience_level': 'wizard'},
        {'desired_position': 'a' * 121},
    ],
)
async def test_put_with_invalid_data_returns_422(
    api: AsyncClient, access_token: str, payload: dict[str, str]
) -> None:
    response = await api.put('/profile/me', json=payload, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_users_only_see_their_own_profile(api: AsyncClient, access_token: str) -> None:
    _, other_token = await register_and_login(api, 'other@example.com')

    await api.put('/profile/me', json=FULL_PROFILE, headers=auth_header(access_token))
    response = await api.get('/profile/me', headers=auth_header(other_token))

    assert response.json()['desired_position'] is None


async def test_put_locations_then_get_returns_them(api: AsyncClient, access_token: str) -> None:
    put_response = await api.put(
        LOCATIONS_URL, json={'locations': ['Wroclaw', 'Remote']}, headers=auth_header(access_token)
    )
    get_response = await api.get('/profile/me', headers=auth_header(access_token))

    assert put_response.status_code == status.HTTP_200_OK
    for body in (put_response.json(), get_response.json()):
        assert sorted(body['preferred_locations']) == ['Remote', 'Wroclaw']


async def test_second_put_locations_replaces_the_list(api: AsyncClient, access_token: str) -> None:
    await api.put(
        LOCATIONS_URL, json={'locations': ['Wroclaw', 'Remote']}, headers=auth_header(access_token)
    )
    response = await api.put(
        LOCATIONS_URL, json={'locations': ['Krakow']}, headers=auth_header(access_token)
    )

    assert response.json()['preferred_locations'] == ['Krakow']


async def test_put_empty_locations_clears_the_list(api: AsyncClient, access_token: str) -> None:
    await api.put(
        LOCATIONS_URL, json={'locations': ['Wroclaw', 'Remote']}, headers=auth_header(access_token)
    )
    response = await api.put(
        LOCATIONS_URL, json={'locations': []}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['preferred_locations'] == []


async def test_put_locations_removes_case_insensitive_duplicates(
    api: AsyncClient, access_token: str
) -> None:
    response = await api.put(
        LOCATIONS_URL,
        json={'locations': ['Wroclaw', 'wroclaw', ' WROCLAW ']},
        headers=auth_header(access_token),
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['preferred_locations'] == ['Wroclaw']


@pytest.mark.parametrize(
    'locations',
    [
        [''],
        ['   '],
        ['a' * 101],
        [f'City {i}' for i in range(11)],
    ],
    ids=['empty', 'whitespace', 'too-long', 'too-many'],
)
async def test_put_invalid_locations_returns_422(
    api: AsyncClient, access_token: str, locations: list[str]
) -> None:
    response = await api.put(
        LOCATIONS_URL, json={'locations': locations}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_put_locations_keeps_profile_fields(api: AsyncClient, access_token: str) -> None:
    await api.put('/profile/me', json=FULL_PROFILE, headers=auth_header(access_token))
    response = await api.put(
        LOCATIONS_URL, json={'locations': ['Remote']}, headers=auth_header(access_token)
    )

    body = response.json()
    assert body['preferred_locations'] == ['Remote']
    assert body['desired_position'] == FULL_PROFILE['desired_position']


async def test_put_employment_types_then_get_returns_them(
    api: AsyncClient, access_token: str
) -> None:
    put_response = await api.put(
        EMPLOYMENT_TYPES_URL,
        json={'employment_types': ['full_time', 'b2b']},
        headers=auth_header(access_token),
    )
    get_response = await api.get('/profile/me', headers=auth_header(access_token))

    assert put_response.status_code == status.HTTP_200_OK
    for body in (put_response.json(), get_response.json()):
        assert sorted(body['preferred_employment_types']) == ['b2b', 'full_time']


async def test_second_put_employment_types_replaces_the_list(
    api: AsyncClient, access_token: str
) -> None:
    await api.put(
        EMPLOYMENT_TYPES_URL,
        json={'employment_types': ['full_time', 'b2b']},
        headers=auth_header(access_token),
    )
    response = await api.put(
        EMPLOYMENT_TYPES_URL,
        json={'employment_types': ['contract']},
        headers=auth_header(access_token),
    )

    assert response.json()['preferred_employment_types'] == ['contract']


async def test_put_empty_employment_types_clears_the_list(
    api: AsyncClient, access_token: str
) -> None:
    await api.put(
        EMPLOYMENT_TYPES_URL,
        json={'employment_types': ['full_time', 'b2b']},
        headers=auth_header(access_token),
    )
    response = await api.put(
        EMPLOYMENT_TYPES_URL, json={'employment_types': []}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['preferred_employment_types'] == []


async def test_put_employment_types_stores_duplicates_once(
    api: AsyncClient, access_token: str
) -> None:
    response = await api.put(
        EMPLOYMENT_TYPES_URL,
        json={'employment_types': ['b2b', 'b2b', 'full_time']},
        headers=auth_header(access_token),
    )

    assert response.status_code == status.HTTP_200_OK
    assert sorted(response.json()['preferred_employment_types']) == ['b2b', 'full_time']


@pytest.mark.parametrize(
    'value',
    ['freelance', 'B2B', '', 5],
    ids=['unknown', 'wrong-case', 'empty', 'not-a-string'],
)
async def test_put_invalid_employment_type_returns_422(
    api: AsyncClient, access_token: str, value: str | int
) -> None:
    response = await api.put(
        EMPLOYMENT_TYPES_URL, json={'employment_types': [value]}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_put_employment_types_keeps_locations(api: AsyncClient, access_token: str) -> None:
    await api.put(LOCATIONS_URL, json={'locations': ['Remote']}, headers=auth_header(access_token))
    response = await api.put(
        EMPLOYMENT_TYPES_URL, json={'employment_types': ['b2b']}, headers=auth_header(access_token)
    )

    body = response.json()
    assert body['preferred_employment_types'] == ['b2b']
    assert body['preferred_locations'] == ['Remote']


async def technology_names(db: AsyncSession) -> list[str]:
    return sorted((await db.scalars(select(Technology.name))).all())


async def test_put_skills_creates_missing_technologies(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    put_response = await api.put(
        SKILLS_URL, json={'skills': ['Python', 'FastAPI']}, headers=auth_header(access_token)
    )
    get_response = await api.get('/profile/me', headers=auth_header(access_token))

    assert put_response.status_code == status.HTTP_200_OK
    for body in (put_response.json(), get_response.json()):
        assert sorted(body['skills']) == ['FastAPI', 'Python']
    assert await technology_names(db) == ['FastAPI', 'Python']


async def test_put_skills_reuses_existing_technology_ignoring_case(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    await api.put(SKILLS_URL, json={'skills': ['Python']}, headers=auth_header(access_token))
    response = await api.put(
        SKILLS_URL, json={'skills': ['python']}, headers=auth_header(access_token)
    )

    assert response.json()['skills'] == ['Python']
    assert await technology_names(db) == ['Python']


async def test_users_share_the_same_technology(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    _, other_token = await register_and_login(api, 'other@example.com')

    await api.put(SKILLS_URL, json={'skills': ['Python']}, headers=auth_header(access_token))
    response = await api.put(
        SKILLS_URL, json={'skills': ['python']}, headers=auth_header(other_token)
    )

    assert response.json()['skills'] == ['Python']
    assert await technology_names(db) == ['Python']


async def test_second_put_skills_replaces_the_list(api: AsyncClient, access_token: str) -> None:
    await api.put(
        SKILLS_URL, json={'skills': ['Python', 'FastAPI']}, headers=auth_header(access_token)
    )
    response = await api.put(
        SKILLS_URL, json={'skills': ['Docker']}, headers=auth_header(access_token)
    )

    assert response.json()['skills'] == ['Docker']


async def test_put_empty_skills_clears_the_list(api: AsyncClient, access_token: str) -> None:
    await api.put(
        SKILLS_URL, json={'skills': ['Python', 'FastAPI']}, headers=auth_header(access_token)
    )
    response = await api.put(SKILLS_URL, json={'skills': []}, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['skills'] == []


async def test_removing_a_skill_keeps_the_technology(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    await api.put(SKILLS_URL, json={'skills': ['Python']}, headers=auth_header(access_token))
    response = await api.put(SKILLS_URL, json={'skills': []}, headers=auth_header(access_token))

    assert response.json()['skills'] == []
    assert await technology_names(db) == ['Python']


async def test_put_skills_removes_case_insensitive_duplicates(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    response = await api.put(
        SKILLS_URL,
        json={'skills': ['Python', 'python', ' PYTHON ']},
        headers=auth_header(access_token),
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['skills'] == ['Python']
    assert await technology_names(db) == ['Python']


@pytest.mark.parametrize(
    'skills',
    [
        [''],
        ['   '],
        ['a' * 51],
        [f'Tech {i}' for i in range(51)],
    ],
    ids=['empty', 'whitespace', 'too-long', 'too-many'],
)
async def test_put_invalid_skills_returns_422(
    api: AsyncClient, access_token: str, skills: list[str]
) -> None:
    response = await api.put(SKILLS_URL, json={'skills': skills}, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def save_full_profile(api: AsyncClient, token: str) -> None:
    """Fill in every part of the profile, so a delete has something to remove."""
    await api.put('/profile/me', json=FULL_PROFILE, headers=auth_header(token))
    await api.put(LOCATIONS_URL, json={'locations': ['Remote']}, headers=auth_header(token))
    await api.put(
        EMPLOYMENT_TYPES_URL, json={'employment_types': ['b2b']}, headers=auth_header(token)
    )
    await api.put(SKILLS_URL, json={'skills': ['Python']}, headers=auth_header(token))


async def test_delete_profile_clears_everything(api: AsyncClient, access_token: str) -> None:
    await save_full_profile(api, access_token)

    delete_response = await api.delete('/profile/me', headers=auth_header(access_token))
    get_response = await api.get('/profile/me', headers=auth_header(access_token))

    assert delete_response.status_code == status.HTTP_204_NO_CONTENT
    assert delete_response.content == b''
    assert get_response.json() == EMPTY_PROFILE


async def test_delete_profile_keeps_the_account(api: AsyncClient, access_token: str) -> None:
    await save_full_profile(api, access_token)
    await api.delete('/profile/me', headers=auth_header(access_token))

    login_response = await api.post(
        '/auth/login', data={'username': USER_EMAIL, 'password': PASSWORD}
    )
    get_response = await api.get('/profile/me', headers=auth_header(access_token))

    assert login_response.status_code == status.HTTP_200_OK
    assert get_response.status_code == status.HTTP_200_OK


async def test_delete_profile_keeps_technologies(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    await save_full_profile(api, access_token)
    await api.delete('/profile/me', headers=auth_header(access_token))

    assert await technology_names(db) == ['Python']


async def test_delete_profile_is_idempotent(api: AsyncClient, access_token: str) -> None:
    first = await api.delete('/profile/me', headers=auth_header(access_token))
    second = await api.delete('/profile/me', headers=auth_header(access_token))

    assert first.status_code == status.HTTP_204_NO_CONTENT
    assert second.status_code == status.HTTP_204_NO_CONTENT


async def test_delete_profile_only_deletes_own_data(api: AsyncClient, access_token: str) -> None:
    _, other_token = await register_and_login(api, 'other@example.com')
    await save_full_profile(api, access_token)
    await save_full_profile(api, other_token)

    await api.delete('/profile/me', headers=auth_header(access_token))
    body = (await api.get('/profile/me', headers=auth_header(other_token))).json()

    assert body['desired_position'] == FULL_PROFILE['desired_position']
    assert body['preferred_locations'] == ['Remote']
    assert body['preferred_employment_types'] == ['b2b']
    assert body['skills'] == ['Python']


async def test_name_and_bio_are_not_kept(
    api: AsyncClient, access_token: str, db: AsyncSession
) -> None:
    """The profile has no name or bio (data minimisation): sent ones are ignored."""
    response = await api.put(
        '/profile/me',
        json={**FULL_PROFILE, 'first_name': 'John', 'last_name': 'Example', 'bio': 'Hi'},
        headers=auth_header(access_token),
    )

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    for field in ('first_name', 'last_name', 'bio'):
        assert field not in body
    assert not hasattr((await db.scalars(select(UserProfile))).one(), 'bio')
