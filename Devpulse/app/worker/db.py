from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


@asynccontextmanager
async def worker_session() -> AsyncIterator[AsyncSession]:
    """Engine dibuat per task di event loop task itu sendiri, lalu dibuang.

    NullPool: koneksi asyncpg terikat ke event loop yang membuatnya. Setiap task memakai
    asyncio.run() dengan loop baru, jadi koneksi dari pool tidak boleh dipakai ulang.
    """
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            yield session
    finally:
        await engine.dispose()
