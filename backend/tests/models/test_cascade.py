from sqlalchemy import LargeBinary, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Resume,
    Role,
    Technology,
    User,
    UserPreferredEmploymentType,
    UserPreferredLocation,
    UserProfile,
)
from app.models.enums import EmploymentType, ExperienceLevel
from app.models.role import RoleName
from app.models.technology import user_technologies
from tests.helpers import USER_EMAIL


async def count(db: AsyncSession, model: object) -> int:
    return await db.scalar(select(func.count()).select_from(model)) or 0  # type: ignore[arg-type]


async def test_deleting_user_deletes_profile_and_preferences_but_keeps_technologies(
    db: AsyncSession,
) -> None:
    role = await db.scalar(select(Role).where(Role.name == RoleName.USER))
    assert role is not None
    python = Technology(name='Python')
    user = User(
        email=USER_EMAIL,
        hashed_password='not-a-real-hash',
        role=role,
        profile=UserProfile(
            desired_position='Backend developer', experience_level=ExperienceLevel.JUNIOR
        ),
        preferred_locations=[UserPreferredLocation(location='Remote')],
        preferred_employment_types=[
            UserPreferredEmploymentType(employment_type=EmploymentType.B2B)
        ],
        technologies=[python],
    )
    db.add(user)
    await db.flush()
    assert await count(db, UserProfile) == 1
    assert await count(db, user_technologies) == 1

    await db.delete(user)
    await db.flush()

    assert await count(db, UserProfile) == 0
    assert await count(db, UserPreferredLocation) == 0
    assert await count(db, UserPreferredEmploymentType) == 0
    assert await count(db, user_technologies) == 0
    assert await db.scalar(select(Technology).where(Technology.name == 'Python')) is not None


async def test_deleting_user_deletes_their_resumes(db: AsyncSession) -> None:
    role = await db.scalar(select(Role).where(Role.name == RoleName.USER))
    assert role is not None
    user = User(email=USER_EMAIL, hashed_password='not-a-real-hash', role=role)
    db.add(user)
    await db.flush()
    db.add(Resume(user_id=user.id, label='Backend CV', file_name='cv.pdf', text='Python'))
    await db.flush()
    assert await count(db, Resume) == 1

    await db.delete(user)
    await db.flush()

    assert await count(db, Resume) == 0


def test_no_resume_column_holds_file_bytes() -> None:
    """We keep the CV's text, never the PDF itself."""
    types = [type(column.type) for column in Resume.__table__.columns]
    assert LargeBinary not in types
    assert not any(issubclass(t, LargeBinary) for t in types)
