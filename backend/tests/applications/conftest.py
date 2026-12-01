import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobOffer
from tests.conftest import register_and_login
from tests.helpers import make_offer


@pytest.fixture
async def offer(db: AsyncSession) -> JobOffer:
    """A public offer everyone can see."""
    offer = make_offer('https://example.com/jobs/1', title='Python Developer')
    db.add(offer)
    await db.flush()
    return offer


@pytest.fixture
async def second_offer(db: AsyncSession) -> JobOffer:
    offer = make_offer(
        'https://example.com/jobs/2', title='Data Engineer', company_name='Northwind'
    )
    db.add(offer)
    await db.flush()
    return offer


@pytest.fixture
async def other_token(api: AsyncClient) -> str:
    _, token = await register_and_login(api, 'other@example.com')
    return token
