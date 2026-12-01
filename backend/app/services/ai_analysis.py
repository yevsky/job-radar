"""Run match analyses for the API: offers from the database (stored) and search results (not).

The scoring itself is in services/analysis.py; this module only finds the inputs (offer,
profile, CV text) for one user and stores the result.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProvider
from app.models import AiAnalysis, JobOffer, User
from app.schemas.analysis import AnalysisResult
from app.schemas.job_offer import JobOfferImport
from app.schemas.profile import ProfileRead
from app.schemas.search import SearchResult
from app.services.analysis import analyse
from app.services.job_offer import OfferNotFoundError, visible_to
from app.services.profile import to_profile_read
from app.services.resume import get_resume


class EmptyProfileError(Exception):
    """The profile has neither a desired position nor a skill, so there is nothing to match."""


def profile_for_analysis(user: User) -> ProfileRead:
    """The user's profile, or EmptyProfileError if a match would be meaningless."""
    profile = to_profile_read(user)
    if not profile.desired_position and not profile.skills:
        raise EmptyProfileError
    return profile


async def resume_text(db: AsyncSession, user_id: int, resume_id: int | None) -> str | None:
    """The text of the user's CV, None without one; another user's CV is ResumeNotFoundError."""
    if resume_id is None:
        return None
    return (await get_resume(db, user_id, resume_id)).text


def offer_as_import(offer: JobOffer) -> JobOfferImport:
    """A database offer in the shape the analysis reads (the same as a search result's)."""
    return JobOfferImport.model_validate(
        {
            'title': offer.title,
            'company_name': offer.company_name,
            'url': offer.url,
            'location': offer.location,
            'experience_level': offer.experience_level,
            'employment_type': offer.employment_type,
            'deadline': offer.deadline,
            'technologies': [t.name for t in offer.technologies],
            'description': offer.description,
        }
    )


async def get_visible_offer(db: AsyncSession, offer_id: int, user_id: int) -> JobOffer:
    offer = await db.scalar(select(JobOffer).where(JobOffer.id == offer_id, visible_to(user_id)))
    if offer is None:
        raise OfferNotFoundError
    return offer


async def analyse_offer(
    db: AsyncSession, provider: AIProvider, user: User, offer_id: int, resume_id: int | None
) -> AiAnalysis:
    """Analyse an offer the user can see and store the result as a new row.

    Checks run before the (slow) AI call: offer, then CV, then profile.
    Raises OfferNotFoundError, ResumeNotFoundError, EmptyProfileError, or the AI errors.
    """
    offer = await get_visible_offer(db, offer_id, user.id)
    cv_text = await resume_text(db, user.id, resume_id)
    profile = profile_for_analysis(user)

    result = await analyse(provider, offer_as_import(offer), profile, cv_text)
    return await store_analysis(db, user.id, offer.id, resume_id, result)


async def store_analysis(
    db: AsyncSession, user_id: int, offer_id: int, resume_id: int | None, result: AnalysisResult
) -> AiAnalysis:
    """Keep an analysis as a new row (also used when a search result analysed in the chat
    is saved, so the offer page shows the same card)."""
    row = AiAnalysis(
        user_id=user_id,
        job_offer_id=offer_id,
        resume_id=resume_id,
        **result.model_dump(exclude={'breakdown'}),
        breakdown=result.breakdown.model_dump(),
    )
    db.add(row)
    await db.commit()
    return row


async def latest_analysis(db: AsyncSession, user_id: int, offer_id: int) -> AiAnalysis | None:
    """The user's newest analysis of the offer; other users' analyses are never returned."""
    await get_visible_offer(db, offer_id, user_id)
    found: AiAnalysis | None = await db.scalar(
        select(AiAnalysis)
        .where(AiAnalysis.user_id == user_id, AiAnalysis.job_offer_id == offer_id)
        .order_by(AiAnalysis.created_at.desc(), AiAnalysis.id.desc())
        .limit(1)
    )
    return found


async def analyse_search_result(
    db: AsyncSession, provider: AIProvider, user: User, result: SearchResult, resume_id: int | None
) -> AnalysisResult:
    """Analyse a search result without storing anything (search results aren't stored)."""
    cv_text = await resume_text(db, user.id, resume_id)
    profile = profile_for_analysis(user)
    return await analyse(provider, result, profile, cv_text)
