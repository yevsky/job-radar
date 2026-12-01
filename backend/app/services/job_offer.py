from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Application, JobOffer, Technology
from app.schemas.job_offer import (
    AdminJobOfferFilters,
    AdminJobOfferItem,
    AdminJobOfferPage,
    JobOfferFilters,
    JobOfferListItem,
    JobOfferPage,
    JobOfferRead,
    MyOfferApplication,
    MyOfferItem,
)


class OfferNotFoundError(Exception):
    """The offer doesn't exist, or it is someone else's private offer."""


class NotOfferOwnerError(Exception):
    """The offer is public, or added by someone else, so this user can't delete it."""


def visible_to(user_id: int) -> ColumnElement[bool]:
    """SQL condition: public offers, plus the private ones this user added."""
    return or_(JobOffer.owner_id.is_(None), JobOffer.owner_id == user_id)


def to_list_item(offer: JobOffer) -> JobOfferListItem:
    return JobOfferListItem(
        id=offer.id,
        title=offer.title,
        company_name=offer.company_name,
        location=offer.location,
        employment_type=offer.employment_type,
        experience_level=offer.experience_level,
        deadline=offer.deadline,
        technologies=sorted(t.name for t in offer.technologies),
    )


async def list_job_offers(
    db: AsyncSession,
    user_id: int,
    limit: int,
    offset: int,
    filters: JobOfferFilters,
    public_only: bool = False,
) -> JobOfferPage:
    """Active offers the user can see, newest first.

    `public_only` leaves out the user's own private offers: the job board shows only the
    offers posted on the site, and the private ones live on the "My offers" page.
    """
    shown = JobOffer.owner_id.is_(None) if public_only else visible_to(user_id)
    query = select(JobOffer).where(JobOffer.is_active, shown)

    for name in filters.technologies:
        query = query.where(JobOffer.technologies.any(func.lower(Technology.name) == name.lower()))
    if filters.location:
        query = query.where(JobOffer.location.icontains(filters.location, autoescape=True))
    if filters.experience_levels:
        query = query.where(JobOffer.experience_level.in_(filters.experience_levels))
    if filters.employment_types:
        query = query.where(JobOffer.employment_type.in_(filters.employment_types))

    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0

    offers = (
        await db.scalars(
            query.options(selectinload(JobOffer.technologies))
            .order_by(JobOffer.created_at.desc(), JobOffer.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return JobOfferPage(
        items=[to_list_item(offer) for offer in offers],
        total=total,
        limit=limit,
        offset=offset,
    )


def to_read(offer: JobOffer) -> JobOfferRead:
    return JobOfferRead(
        id=offer.id,
        title=offer.title,
        company_name=offer.company_name,
        location=offer.location,
        employment_type=offer.employment_type,
        experience_level=offer.experience_level,
        deadline=offer.deadline,
        technologies=sorted(t.name for t in offer.technologies),
        source=offer.source,
        found_via=offer.found_via,
        url=offer.url,
        description=offer.description,
        is_active=offer.is_active,
        is_private=offer.owner_id is not None,
        last_seen_at=offer.last_seen_at,
        created_at=offer.created_at,
    )


async def list_my_offers(db: AsyncSession, user_id: int) -> list[MyOfferItem]:
    """Every offer the user added (from search, the browser or by hand) or tracks.

    A public offer shows up once the user saves it or applies to it. Hidden and expired
    offers are kept, because the user still tracks them. Newest first.
    """
    applications = {
        a.job_offer_id: a
        for a in await db.scalars(select(Application).where(Application.user_id == user_id))
    }
    offers = (
        await db.scalars(
            select(JobOffer)
            .where(or_(JobOffer.owner_id == user_id, JobOffer.id.in_(list(applications))))
            .options(selectinload(JobOffer.technologies))
        )
    ).all()

    items = []
    for offer in offers:
        application = applications.get(offer.id)
        mine = offer.owner_id == user_id
        added_at = offer.created_at if mine or application is None else application.created_at
        items.append(
            MyOfferItem(
                **to_list_item(offer).model_dump(),
                source=offer.source,
                found_via=offer.found_via,
                url=offer.url,
                is_active=offer.is_active,
                is_private=mine,
                added_at=added_at,
                application=None
                if application is None
                else MyOfferApplication(
                    id=application.id,
                    status=application.status,
                    updated_at=application.updated_at,
                ),
            )
        )
    items.sort(key=lambda item: (item.added_at, item.id), reverse=True)
    return items


async def get_job_offer(db: AsyncSession, offer_id: int, user_id: int) -> JobOfferRead | None:
    offer = await db.scalar(select(JobOffer).where(JobOffer.id == offer_id, visible_to(user_id)))
    if offer is None:
        return None
    return to_read(offer)


async def delete_own_offer(db: AsyncSession, offer_id: int, user_id: int) -> None:
    """Delete a private offer the user added; raise if it isn't theirs."""
    offer = await db.scalar(select(JobOffer).where(JobOffer.id == offer_id, visible_to(user_id)))
    if offer is None:
        raise OfferNotFoundError
    if offer.owner_id != user_id:
        raise NotOfferOwnerError
    await db.delete(offer)
    await db.commit()


async def get_public_offer(db: AsyncSession, offer_id: int) -> JobOffer | None:
    """An offer everyone can see; private offers are left out, even for admins."""
    found: JobOffer | None = await db.scalar(
        select(JobOffer).where(JobOffer.id == offer_id, JobOffer.owner_id.is_(None))
    )
    return found


async def set_job_offer_active(
    db: AsyncSession, offer_id: int, is_active: bool
) -> JobOfferRead | None:
    """Show or hide a public offer in the list; return None if there is no such offer."""
    offer = await get_public_offer(db, offer_id)
    if offer is None:
        return None
    offer.is_active = is_active
    await db.commit()
    return to_read(offer)


async def delete_job_offer(db: AsyncSession, offer_id: int) -> bool:
    """Delete a public offer and its technology links; return False if there is no such offer."""
    offer = await get_public_offer(db, offer_id)
    if offer is None:
        return False
    await db.delete(offer)
    await db.commit()
    return True


async def list_public_offers(
    db: AsyncSession, limit: int, offset: int, filters: AdminJobOfferFilters
) -> AdminJobOfferPage:
    """Public offers for the admin overview, newest first, hidden ones too.

    Private offers (saved from a search or added by a user) are never listed: they belong to
    one user. `saved_by` counts the users who track the offer on their board.
    """
    query = select(JobOffer).where(JobOffer.owner_id.is_(None))
    if filters.q and filters.q.strip():
        text = filters.q.strip()
        query = query.where(
            or_(
                JobOffer.title.icontains(text, autoescape=True),
                JobOffer.company_name.icontains(text, autoescape=True),
            )
        )
    if filters.source is not None:
        query = query.where(JobOffer.source == filters.source)
    if filters.is_active is not None:
        query = query.where(JobOffer.is_active.is_(filters.is_active))

    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0

    saved_by = (
        select(func.count())
        .select_from(Application)
        .where(Application.job_offer_id == JobOffer.id)
        .scalar_subquery()
    )
    rows = (
        await db.execute(
            query.add_columns(saved_by)
            .options(selectinload(JobOffer.technologies))
            .order_by(JobOffer.created_at.desc(), JobOffer.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items = [
        AdminJobOfferItem(
            **to_list_item(offer).model_dump(),
            source=offer.source,
            found_via=offer.found_via,
            url=offer.url,
            is_active=offer.is_active,
            last_seen_at=offer.last_seen_at,
            created_at=offer.created_at,
            saved_by=count,
        )
        for offer, count in rows
    ]
    return AdminJobOfferPage(items=items, total=total, limit=limit, offset=offset)
