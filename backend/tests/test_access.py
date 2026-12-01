"""Who may call which route: every route needs a login, every /admin route the admin role.

One table test instead of a 401 and a 403 test next to every endpoint. The routes are read
from the OpenAPI schema, so a new route is checked without writing a test for it, and a
route someone forgets to protect makes this test fail.
"""

import re

import pytest
from fastapi import status
from httpx import AsyncClient

from app.main import app
from tests.helpers import auth_header

PUBLIC = {
    ('GET', '/health'),
    ('POST', '/auth/register'),
    ('POST', '/auth/login'),
    ('POST', '/auth/refresh'),
    ('POST', '/auth/logout'),
}

ROUTES = sorted(
    (method.upper(), path)
    for path, operations in app.openapi()['paths'].items()
    for method in operations
)
PROTECTED = [route for route in ROUTES if route not in PUBLIC]
ADMIN_ONLY = [route for route in PROTECTED if route[1].startswith('/admin')]


def concrete(path: str) -> str:
    """'/job-offers/{offer_id}' -> '/job-offers/1': the guard answers before the id is used."""
    return re.sub(r'\{[^}]+\}', '1', path)


def route_id(route: tuple[str, str]) -> str:
    return f'{route[0]} {route[1]}'


def test_public_routes_still_exist() -> None:
    assert set(ROUTES) >= PUBLIC


@pytest.mark.parametrize('route', PROTECTED, ids=route_id)
async def test_route_needs_a_login(api: AsyncClient, route: tuple[str, str]) -> None:
    method, path = route

    response = await api.request(method, concrete(path))

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.parametrize('route', ADMIN_ONLY, ids=route_id)
async def test_admin_route_refuses_a_normal_user(
    api: AsyncClient, access_token: str, route: tuple[str, str]
) -> None:
    method, path = route

    response = await api.request(method, concrete(path), headers=auth_header(access_token))

    assert response.status_code == status.HTTP_403_FORBIDDEN
