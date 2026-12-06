import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings


async def main() -> None:
    engine = create_async_engine(get_settings().database_url)
    async with engine.connect() as conn:
        print((await conn.execute(text("SELECT version()"))).scalar_one())
    await engine.dispose()


asyncio.run(main())
