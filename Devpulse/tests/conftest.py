import os
import secrets
from collections.abc import AsyncIterator, Iterator
from fakeredis import FakeAsyncRedis, FakeServer

import pytest
import pytest_asyncio
from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool
from app.core.redis import get_redis

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or dotenv_values(".env").get(
    "TEST_DATABASE_URL"
)
if not TEST_DATABASE_URL:
    pytest.exit("TEST_DATABASE_URL belum diisi (.env).", returncode=2)

# Pengaman: test membuat dan menghapus tabel, jadi hanya boleh ke database *_test.
_db_name = make_url(TEST_DATABASE_URL).database or ""
if not _db_name.endswith("_test"):
    pytest.exit(f"Database test harus berakhiran '_test' (sekarang: '{_db_name}').", returncode=2)

# Harus diset SEBELUM import app.*, karena engine dibuat saat import.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ENVIRONMENT"] = "testing"
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ["SECRET_KEY"] = secrets.token_hex(32)
os.environ["ALLOW_PRIVATE_TARGETS"] = "false"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.database.session import get_db  # noqa: E402
from app.main import app


@pytest.fixture(scope="session")
def migrated_database() -> Iterator[None]:
    cfg = Config("alembic.ini")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    command.downgrade(cfg, "base")


@pytest_asyncio.fixture
async def db_session(migrated_database: None) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as connection:
        outer = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http_client:
        yield http_client
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def api(client: AsyncClient) -> AsyncIterator[AsyncClient]:

    fake = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    yield client
    app.dependency_overrides.pop(get_redis, None)
    await fake.aclose()
