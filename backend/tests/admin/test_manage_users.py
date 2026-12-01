"""PATCH /admin/users/{id}/role and DELETE /admin/users/{id}."""

from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application, JobOffer, User, UserProfile
from app.models.enums import ApplicationStatus
from tests.conftest import register_and_login
from tests.helpers import ADMIN_EMAIL, USER_EMAIL, auth_header, make_offer


async def admin_id(api: AsyncClient, admin_token: str) -> int:
    return int((await api.get('/auth/me', headers=auth_header(admin_token))).json()['id'])


# role in the user list and /auth/me


async def test_user_list_shows_each_role_by_name(
    api: AsyncClient, admin_token: str, registered_user_id: int
) -> None:
    del registered_user_id

    users = (await api.get('/admin/users', headers=auth_header(admin_token))).json()

    assert {user['email']: user['role'] for user in users} == {
        USER_EMAIL: 'user',
        ADMIN_EMAIL: 'admin',
    }
    assert all('hashed_password' not in user for user in users)


async def test_auth_me_shows_the_role(api: AsyncClient, access_token: str) -> None:
    body = (await api.get('/auth/me', headers=auth_header(access_token))).json()

    assert body['role'] == 'user'


# PATCH /admin/users/{id}/role


async def test_admin_makes_a_user_an_admin(
    api: AsyncClient, admin_token: str, registered_user_id: int
) -> None:
    response = await api.patch(
        f'/admin/users/{registered_user_id}/role',
        json={'role': 'admin'},
        headers=auth_header(admin_token),
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['role'] == 'admin'
    assert response.json()['email'] == USER_EMAIL


async def test_new_admin_can_open_admin_pages_at_once(
    api: AsyncClient, admin_token: str, registered_user_id: int, access_token: str
) -> None:
    """The role is read from the database on every request, so no new login is needed."""
    await api.patch(
        f'/admin/users/{registered_user_id}/role',
        json={'role': 'admin'},
        headers=auth_header(admin_token),
    )

    response = await api.get('/admin/users', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_200_OK


async def test_admin_turns_an_admin_back_into_a_user(api: AsyncClient, admin_token: str) -> None:
    other_id, other_token = await register_and_login(api, 'other@example.com')
    await api.patch(
        f'/admin/users/{other_id}/role', json={'role': 'admin'}, headers=auth_header(admin_token)
    )

    response = await api.patch(
        f'/admin/users/{other_id}/role', json={'role': 'user'}, headers=auth_header(admin_token)
    )

    assert response.json()['role'] == 'user'
    forbidden = await api.get('/admin/users', headers=auth_header(other_token))
    assert forbidden.status_code == status.HTTP_403_FORBIDDEN


async def test_admin_cannot_change_their_own_role(api: AsyncClient, admin_token: str) -> None:
    own_id = await admin_id(api, admin_token)

    response = await api.patch(
        f'/admin/users/{own_id}/role', json={'role': 'user'}, headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert (await api.get('/auth/me', headers=auth_header(admin_token))).json()['role'] == 'admin'


async def test_unknown_role_returns_422(
    api: AsyncClient, admin_token: str, registered_user_id: int
) -> None:
    response = await api.patch(
        f'/admin/users/{registered_user_id}/role',
        json={'role': 'owner'},
        headers=auth_header(admin_token),
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_changing_the_role_of_a_missing_user_returns_404(
    api: AsyncClient, admin_token: str
) -> None:
    response = await api.patch(
        '/admin/users/999999/role', json={'role': 'admin'}, headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


# DELETE /admin/users/{id}


async def test_admin_deletes_a_user(
    api: AsyncClient, admin_token: str, registered_user_id: int
) -> None:
    response = await api.delete(
        f'/admin/users/{registered_user_id}', headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_204_NO_CONTENT
    emails = [
        user['email']
        for user in (await api.get('/admin/users', headers=auth_header(admin_token))).json()
    ]
    assert emails == [ADMIN_EMAIL]


async def test_deleted_users_token_stops_working(
    api: AsyncClient, admin_token: str, registered_user_id: int, access_token: str
) -> None:
    await api.delete(f'/admin/users/{registered_user_id}', headers=auth_header(admin_token))

    response = await api.get('/auth/me', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


async def test_deleting_a_user_deletes_their_data_but_keeps_public_offers(
    api: AsyncClient, admin_token: str, registered_user_id: int, db: AsyncSession
) -> None:
    public = make_offer('https://example.com/public')
    private = make_offer('https://example.com/private', owner_id=registered_user_id)
    db.add_all(
        [public, private, UserProfile(user_id=registered_user_id, desired_position='Tester')]
    )
    await db.flush()
    db.add(
        Application(
            user_id=registered_user_id, job_offer_id=public.id, status=ApplicationStatus.SAVED
        )
    )
    await db.flush()

    await api.delete(f'/admin/users/{registered_user_id}', headers=auth_header(admin_token))

    db.expire_all()
    assert await db.get(User, registered_user_id) is None
    assert await db.scalar(select(func.count()).select_from(Application)) == 0
    assert await db.scalar(select(func.count()).select_from(UserProfile)) == 0
    assert (await db.scalars(select(JobOffer.url))).all() == ['https://example.com/public']


async def test_admin_cannot_delete_their_own_account(api: AsyncClient, admin_token: str) -> None:
    response = await api.delete(
        f'/admin/users/{await admin_id(api, admin_token)}', headers=auth_header(admin_token)
    )

    assert response.status_code == status.HTTP_409_CONFLICT


async def test_deleting_a_missing_user_returns_404(api: AsyncClient, admin_token: str) -> None:
    response = await api.delete('/admin/users/999999', headers=auth_header(admin_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
