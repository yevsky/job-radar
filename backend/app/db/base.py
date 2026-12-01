from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase


class Base(AsyncAttrs, DeclarativeBase):
    """Base class for all SQLAlchemy models.

    AsyncAttrs adds `await obj.awaitable_attrs.name` for a relationship that isn't loaded yet.
    """

    pass
