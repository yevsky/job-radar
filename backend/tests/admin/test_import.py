import json
from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobOffer
from app.models.enums import SourceKind
from tests.helpers import auth_header

IMPORT_URL = '/admin/job-offers/import'


def offer_row(number: int, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        'title': f'Backend Developer {number}',
        'company_name': 'Codesky',
        'url': f'https://example.com/jobs/{number}',
        'technologies': ['Python'],
    }
    row.update(overrides)
    return row


async def upload(
    api: AsyncClient, token: str, content: bytes, filename: str = 'offers.json'
) -> Any:
    files = {'file': (filename, content, 'application/json')}
    return await api.post(IMPORT_URL, files=files, headers=auth_header(token))


def as_json(data: object) -> bytes:
    return json.dumps(data).encode()


async def count_offers(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(JobOffer)) or 0


async def test_admin_imports_valid_file(api: AsyncClient, admin_token: str) -> None:
    response = await upload(api, admin_token, as_json([offer_row(1), offer_row(2)]))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {'created': 2, 'updated': 0, 'skipped': 0, 'errors': []}

    listed = (await api.get('/job-offers', headers=auth_header(admin_token))).json()
    assert listed['total'] == 2
    assert sorted(item['title'] for item in listed['items']) == [
        'Backend Developer 1',
        'Backend Developer 2',
    ]


async def test_imported_offers_are_posted(
    api: AsyncClient, admin_token: str, db: AsyncSession
) -> None:
    await upload(api, admin_token, as_json([offer_row(1)]))

    assert (await db.scalars(select(JobOffer.source))).all() == [SourceKind.POSTED]


@pytest.mark.parametrize(
    'content',
    [
        b'[{"title": "Backend"',  # cut off
        b'not json at all',
        b'',  # empty file
        b'\xff\xfe\x00',  # not UTF-8 text
    ],
    ids=['broken', 'text', 'empty', 'binary'],
)
async def test_invalid_json_returns_400(
    api: AsyncClient, admin_token: str, db: AsyncSession, content: bytes
) -> None:
    response = await upload(api, admin_token, content)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['detail'] == 'The file is not valid JSON.'
    assert await count_offers(db) == 0


@pytest.mark.parametrize(
    'data',
    [offer_row(1), 'just a string', 42, [offer_row(1), 'not an object'], [[offer_row(1)]]],
    ids=['object', 'string', 'number', 'mixed-list', 'nested-list'],
)
async def test_json_that_is_not_a_list_of_objects_returns_400(
    api: AsyncClient, admin_token: str, db: AsyncSession, data: object
) -> None:
    response = await upload(api, admin_token, as_json(data))

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['detail'] == 'The file must contain a JSON list of objects.'
    assert await count_offers(db) == 0


async def test_file_over_1_mb_returns_413(
    api: AsyncClient, admin_token: str, db: AsyncSession
) -> None:
    content = b'[' + b' ' * 1_000_000 + b']'  # valid JSON, just too big

    response = await upload(api, admin_token, content)

    assert response.status_code == status.HTTP_413_CONTENT_TOO_LARGE
    assert await count_offers(db) == 0


async def test_file_with_exactly_500_rows_is_accepted(api: AsyncClient, admin_token: str) -> None:
    response = await upload(api, admin_token, as_json([offer_row(n) for n in range(500)]))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['created'] == 500


async def test_file_with_more_than_500_rows_returns_422(
    api: AsyncClient, admin_token: str, db: AsyncSession
) -> None:
    response = await upload(api, admin_token, as_json([offer_row(n) for n in range(501)]))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert await count_offers(db) == 0


async def test_request_without_file_returns_422(api: AsyncClient, admin_token: str) -> None:
    response = await api.post(IMPORT_URL, headers=auth_header(admin_token))

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
