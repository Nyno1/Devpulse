import asyncio

import asyncpg

HOST = "localhost"
PORT = 5432
SUPER_USER = "root"
SUPER_PASSWORD = ""

APP_USER = "devpulse"
APP_PASSWORD = "akramadmin123"


async def main() -> None:
    conn = await asyncpg.connect(
        user=SUPER_USER,
        password=SUPER_PASSWORD or None,
        host=HOST,
        port=PORT,
        database="postgres",
    )
    await conn.execute(f"CREATE USER {APP_USER} WITH PASSWORD '{APP_PASSWORD}'")
    await conn.execute(f"CREATE DATABASE devpulse OWNER {APP_USER}")
    await conn.execute(f"CREATE DATABASE devpulse_test OWNER {APP_USER}")
    await conn.close()
    print("Selesai: user devpulse, database devpulse dan devpulse_test dibuat.")


asyncio.run(main())
