from collections.abc import AsyncIterator, Callable, Iterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.ai.base import AIProvider
from app.ai.fake import FakeAIProvider
from app.core.config import settings
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.engine import async_url
from app.dependencies import get_ai_provider, get_page_reader
from app.main import app
from app.models import Role, User
from app.models.role import RoleName
from app.search_sources.page_reader import FakePageReader, PageReader
from tests.helpers import ADMIN_EMAIL, PASSWORD, USER_EMAIL

TEST_DATABASE_URL = make_url(settings.database_url).set(database='job_radar_test')


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """Calls the app directly in memory (no server, no network), like a browser would."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test') as test_client:
        yield test_client


@pytest.fixture(scope='session')
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(async_url(TEST_DATABASE_URL))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(insert(Role), [{'name': 'user'}, {'name': 'admin'}])
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """One session per test, inside a transaction that is rolled back at the end.

    The app's commits become savepoints, so nothing a test writes is ever kept.
    """
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode='create_savepoint',
            autoflush=False,
            expire_on_commit=False,  # like the app's sessions (app/db/session.py)
        )
        yield session
        await session.close()
        await transaction.rollback()


@pytest.fixture
def api(client: AsyncClient, db: AsyncSession) -> Iterator[AsyncClient]:
    """A test client whose routes use the test database session instead of the real one.

    The AI and the page reader are fakes too, so no test ever calls Ollama or Tavily,
    whatever .env says. use_provider / use_pages swap in other fakes.
    """
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_ai_provider] = lambda: FakeAIProvider()
    app.dependency_overrides[get_page_reader] = lambda: FakePageReader()
    yield client
    app.dependency_overrides.clear()


async def register_and_login(api: AsyncClient, email: str) -> tuple[int, str]:
    """Register a user through the API, log in, and return (user id, access token)."""
    response = await api.post('/auth/register', json={'email': email, 'password': PASSWORD})
    user_id = int(response.json()['id'])
    response = await api.post('/auth/login', data={'username': email, 'password': PASSWORD})
    return user_id, str(response.json()['access_token'])


@pytest.fixture
async def registered_user_id(api: AsyncClient) -> int:
    response = await api.post('/auth/register', json={'email': USER_EMAIL, 'password': PASSWORD})
    return int(response.json()['id'])


@pytest.fixture
async def access_token(api: AsyncClient, registered_user_id: int) -> str:
    del registered_user_id  # requested only so the user is registered before logging in
    response = await api.post('/auth/login', data={'username': USER_EMAIL, 'password': PASSWORD})
    return str(response.json()['access_token'])


@pytest.fixture
async def admin_token(api: AsyncClient, db: AsyncSession) -> str:
    """A token for a user promoted to admin directly in the database.

    The API never lets anyone register as an admin, so the test does it behind the API's back.
    The route and the test share the same `db` session, so the change is visible to the next
    request, and it is rolled back after the test like everything else.
    """
    user_id, token = await register_and_login(api, ADMIN_EMAIL)

    admin_role = await db.scalar(select(Role).where(Role.name == RoleName.ADMIN))
    user = await db.get(User, user_id)
    assert admin_role is not None
    assert user is not None
    user.role = admin_role  # set the relationship, so a cached `user.role` can't go stale
    await db.flush()

    return token


UseProvider = Callable[[AIProvider], None]
UsePages = Callable[[PageReader | None], None]


@pytest.fixture
def use_provider(api: AsyncClient) -> UseProvider:
    """Make the app use the given AI provider instead of the default fake.

    Depends on `api`, whose teardown clears app.dependency_overrides after the test.
    """
    del api  # requested only for its cleanup

    def use(provider: AIProvider) -> None:
        app.dependency_overrides[get_ai_provider] = lambda: provider

    return use


@pytest.fixture
def use_pages(api: AsyncClient) -> UsePages:
    """Make the app read pages with the given reader (no Tavily key)."""
    del api

    def use(reader: PageReader | None) -> None:
        app.dependency_overrides[get_page_reader] = lambda: reader

    return use
