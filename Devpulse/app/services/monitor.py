from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.models import Monitor, User
from app.models.enums import MonitorStatus
from app.repositories.monitor import MonitorRepository
from app.schemas.monitor import MonitorCreate, MonitorUpdate

NAME_TAKEN = "Nama monitor sudah dipakai"
NOT_FOUND = "Monitor tidak ditemukan"


class MonitorService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._monitors = MonitorRepository(session)

    async def create(self, user: User, data: MonitorCreate) -> Monitor:
        user_id = user.id  # dibaca sekarang: setelah rollback, atribut objek ORM kedaluwarsa
        if await self._monitors.name_exists(user_id, data.name):
            raise ConflictError(NAME_TAKEN)

        monitor = Monitor(user_id=user_id, **data.model_dump())
        async with self._name_conflict_guard():
            await self._monitors.add(monitor)
            await self._session.commit()
        await self._session.refresh(monitor)
        return monitor

    async def get(self, user: User, monitor_id: int) -> Monitor:
        return await self._get_owned(user.id, monitor_id)

    async def list(
        self,
        user: User,
        *,
        status: MonitorStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Monitor], int]:
        return await self._monitors.list_for_user(
            user.id, status=status, limit=limit, offset=offset
        )

    async def update(self, user: User, monitor_id: int, data: MonitorUpdate) -> Monitor:
        user_id = user.id
        monitor = await self._get_owned(user_id, monitor_id)
        changes = data.model_dump(exclude_unset=True)

        # Aturan lintas-field harus dicek terhadap nilai gabungan (baru + yang tersimpan).
        interval = changes.get("check_interval_seconds", monitor.check_interval_seconds)
        timeout = changes.get("timeout_seconds", monitor.timeout_seconds)
        if timeout > interval:
            raise ValidationFailedError(
                "timeout_seconds tidak boleh melebihi check_interval_seconds"
            )

        new_name = changes.get("name")
        if (
            new_name is not None
            and new_name != monitor.name
            and await self._monitors.name_exists(user_id, new_name, exclude_id=monitor.id)
        ):
            raise ConflictError(NAME_TAKEN)

        for field, value in changes.items():
            setattr(monitor, field, value)
        await self._commit()
        await self._session.refresh(monitor)
        return monitor

    async def set_status(self, user: User, monitor_id: int, status: MonitorStatus) -> Monitor:
        monitor = await self._get_owned(user.id, monitor_id)
        if monitor.status != status:  # idempotent: mengulang perintah yang sama tidak masalah
            monitor.status = status
            await self._commit()
            await self._session.refresh(monitor)
        return monitor

    async def delete(self, user: User, monitor_id: int) -> None:
        monitor = await self._get_owned(user.id, monitor_id)
        await self._monitors.delete(monitor)
        await self._commit()

    async def _get_owned(self, user_id: int, monitor_id: int) -> Monitor:
        monitor = await self._monitors.get_for_user(monitor_id, user_id)
        if monitor is None:
            raise NotFoundError(NOT_FOUND)  # pesan sama untuk "tidak ada" dan "bukan milikmu"
        return monitor

    @asynccontextmanager
    async def _name_conflict_guard(self) -> AsyncIterator[None]:
        try:
            yield
        except IntegrityError as exc:
            await self._session.rollback()
            if "uq_monitors_user_id_name" in str(exc.orig):
                # Dua request bersamaan memakai nama sama: pengecekan lolos untuk
                # keduanya, tapi constraint UNIQUE di database menolak yang kedua.
                raise ConflictError(NAME_TAKEN) from None
            raise

    async def _commit(self) -> None:
        async with self._name_conflict_guard():
            await self._session.commit()
