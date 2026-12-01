import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Technology
from app.models.job_offer import job_offer_technologies
from tests.helpers import make_offer


async def count_links(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(job_offer_technologies)) or 0


async def test_new_offer_is_active_by_default(db: AsyncSession) -> None:
    offer = make_offer()
    db.add(offer)
    await db.flush()

    assert offer.is_active is True


async def test_deleting_offer_deletes_technology_links_but_keeps_technologies(
    db: AsyncSession,
) -> None:
    offer = make_offer(technologies=[Technology(name='Python'), Technology(name='Docker')])
    db.add(offer)
    await db.flush()
    assert await count_links(db) == 2

    await db.delete(offer)
    await db.flush()

    assert await count_links(db) == 0
    names = (await db.scalars(select(Technology.name).order_by(Technology.name))).all()
    assert names == ['Docker', 'Python']


async def test_two_offers_cannot_share_a_url(db: AsyncSession) -> None:
    db.add_all([make_offer(), make_offer(title='Another title')])

    with pytest.raises(IntegrityError):
        await db.flush()
