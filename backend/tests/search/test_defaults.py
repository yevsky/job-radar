from fastapi import status
from httpx import AsyncClient

from app.schemas.search import SearchQuery
from tests.helpers import USER_EMAIL, auth_header

URL = '/search/defaults'
EMPTY_FORM: dict[str, object] = {
    'position': None,
    'locations': [],
    'country': 'pl',
    'posted_within': None,
    'page': 1,
}


async def fill_profile(api: AsyncClient, token: str, **lists: list[str]) -> None:
    """Save a full profile, then whichever of locations / skills / employment types are given.

    The name and bio are sent too, as an old client would: the profile ignores them.
    """
    profile = {
        'first_name': 'John',
        'last_name': 'Example',
        'bio': 'Secret bio text',
        'experience_level': 'junior',
        'desired_position': 'Python developer',
    }
    headers = auth_header(token)
    assert (
        await api.put('/profile/me', json=profile, headers=headers)
    ).status_code == status.HTTP_200_OK
    urls = {
        'locations': '/profile/me/locations',
        'skills': '/profile/me/skills',
        'employment_types': '/profile/me/employment-types',
    }
    for field, values in lists.items():
        response = await api.put(urls[field], json={field: values}, headers=headers)
        assert response.status_code == status.HTTP_200_OK


async def test_user_without_profile_gets_empty_form(api: AsyncClient, access_token: str) -> None:
    response = await api.get(URL, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == EMPTY_FORM


async def test_full_profile_fills_the_form(api: AsyncClient, access_token: str) -> None:
    await fill_profile(
        api,
        access_token,
        locations=['Wrocław', 'Remote'],
        skills=['Python', 'FastAPI'],
        employment_types=['b2b', 'full_time'],
    )

    response = await api.get(URL, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body['position'] == 'Junior Python developer'  # the profile's level goes in front
    assert sorted(body['locations']) == ['Remote', 'Wrocław']
    assert body['country'] == 'pl'
    assert body['posted_within'] is None
    assert 'skills' not in body  # skills and contract types are not search filters any more


async def test_level_is_not_added_twice(api: AsyncClient, access_token: str) -> None:
    await fill_profile(api, access_token)
    await api.put(
        '/profile/me',
        json={'desired_position': 'Senior Python developer', 'experience_level': 'junior'},
        headers=auth_header(access_token),
    )

    body = (await api.get(URL, headers=auth_header(access_token))).json()

    assert body['position'] == 'Senior Python developer'  # the user's own words win


async def test_position_starts_with_a_capital(api: AsyncClient, access_token: str) -> None:
    await fill_profile(api, access_token)
    await api.put(
        '/profile/me',
        json={'desired_position': 'junior Python Developer', 'experience_level': 'junior'},
        headers=auth_header(access_token),
    )

    body = (await api.get(URL, headers=auth_header(access_token))).json()

    assert body['position'] == 'Junior Python Developer'


async def test_form_takes_at_most_5_locations(api: AsyncClient, access_token: str) -> None:
    locations = [f'City {n}' for n in range(7)]
    await fill_profile(api, access_token, locations=locations)

    body = (await api.get(URL, headers=auth_header(access_token))).json()

    assert len(body['locations']) == 5
    assert set(body['locations']) <= set(locations)


async def test_long_profile_location_fits_in_the_form(api: AsyncClient, access_token: str) -> None:
    long_location = 'L' * 100  # the longest location a profile accepts
    await fill_profile(api, access_token, locations=[long_location])

    response = await api.get(URL, headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['locations'] == [long_location]


async def test_form_has_no_personal_data(api: AsyncClient, access_token: str) -> None:
    await fill_profile(api, access_token, skills=['Python'])

    response = await api.get(URL, headers=auth_header(access_token))

    assert set(response.json()) == set(SearchQuery.model_fields)
    for private in ('John', 'Example', 'Secret bio text', USER_EMAIL):
        assert private not in response.text


async def test_form_can_be_sent_back_unchanged(api: AsyncClient, access_token: str) -> None:
    await fill_profile(api, access_token, skills=['Python'], locations=['Kraków'])

    body = (await api.get(URL, headers=auth_header(access_token))).json()

    assert SearchQuery.model_validate(body).text() == 'Junior Python developer Kraków'
