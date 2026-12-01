"""The async database engine.

The app talks to PostgreSQL through asyncpg. DATABASE_URL in .env keeps the sync psycopg
driver, which Alembic and its migrations still use, so the engine only swaps the driver name.
"""

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings


def async_url(url: str | URL) -> URL:
    """'postgresql+psycopg://...' -> 'postgresql+asyncpg://...': same server, user and database."""
    return make_url(url).set(drivername='postgresql+asyncpg')


engine = create_async_engine(async_url(settings.database_url))
