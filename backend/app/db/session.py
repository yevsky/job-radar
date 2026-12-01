from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.engine import engine

# expire_on_commit=False: after a commit the objects keep their values. With async sessions an
# expired attribute can't be loaded again on access (that would be hidden I/O), so routes can
# still return what they just saved.
SessionLocal = async_sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)
