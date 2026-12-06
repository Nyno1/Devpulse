from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import Base

EXPECTED_TABLES = {
    "users",
    "monitors",
    "incidents",
    "monitor_checks",
    "notifications",
    "notification_preferences",
}


async def test_all_tables_exist(db_session: AsyncSession) -> None:
    connection = await db_session.connection()

    def _tables(sync_conn: Connection) -> set[str]:
        return set(inspect(sync_conn).get_table_names()) - {"alembic_version"}

    assert await connection.run_sync(_tables) == EXPECTED_TABLES


async def test_models_and_migrations_are_in_sync(db_session: AsyncSession) -> None:
    connection = await db_session.connection()

    def _diff(sync_conn: Connection) -> list[object]:
        context = MigrationContext.configure(
            sync_conn, opts={"compare_type": True, "compare_server_default": True}
        )
        return compare_metadata(context, Base.metadata)

    assert await connection.run_sync(_diff) == []
