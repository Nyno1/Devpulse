import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.health_checker import run_check
from app.services.monitor_check import Checker, CheckOutcome, MonitorCheckService
from app.services.scheduler import CheckScheduler, Enqueue
from app.worker.celery_app import celery_app
from app.worker.db import worker_session
from app.worker.redis_client import worker_redis
from app.core.email import get_email_sender
from app.services.notification_delivery import DeliveryReport, NotificationDeliveryService
from app.services.digest import DigestService
from app.utils.time import utcnow

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
RedisFactory = Callable[[], AbstractAsyncContextManager[Redis]]


@celery_app.task(name="devpulse.ping")
def ping() -> str:
    """Task uji untuk memastikan worker dan broker tersambung."""
    return "pong"


# ----------------------------------------------------------------- pengecekan satu monitor


async def run_scheduled_check(
    monitor_id: int,
    *,
    session_factory: SessionFactory = worker_session,
    checker: Checker = run_check,
) -> CheckOutcome | None:
    """Logika task, dipisah dari Celery supaya bisa dites tanpa worker dan tanpa asyncio.run."""
    async with session_factory() as session:
        outcome = await MonitorCheckService(session, checker=checker).run_scheduled(monitor_id)

    if outcome is None:
        logger.info("Monitor %s dilewati (sudah dihapus atau sedang dijeda)", monitor_id)
    else:
        logger.info(
            "Monitor %s dicek: %s -> %s (sukses=%s)",
            monitor_id,
            outcome.previous_state,
            outcome.new_state,
            outcome.check.is_success,
        )
    return outcome


@celery_app.task(name="devpulse.run_monitor_check")
def run_monitor_check(monitor_id: int) -> None:
    asyncio.run(run_scheduled_check(monitor_id))


# ---------------------------------------------------------------------------- dispatcher


def _enqueue_check(monitor_id: int, interval_seconds: int) -> None:
    # expires: pengecekan yang tidak sempat jalan dalam satu interval dibuang, bukan ditumpuk.
    # Pemanggilan ini sinkron (publish ke broker), singkat, dan dilakukan di dalam task sinkron.
    run_monitor_check.apply_async(args=[monitor_id], expires=interval_seconds)


async def run_dispatch(
    *,
    session_factory: SessionFactory = worker_session,
    redis_factory: RedisFactory = worker_redis,
    enqueue: Enqueue = _enqueue_check,
    now: datetime | None = None,
) -> list[int]:
    async with session_factory() as session, redis_factory() as redis:
        scheduler = CheckScheduler(
            session, redis, enqueue, batch_size=get_settings().scheduler_batch_size
        )
        queued = await scheduler.dispatch_due(now)
    if queued:
        logger.info("Mengantrekan %d pengecekan: %s", len(queued), queued)
    return queued


async def run_delivery(
    *,
    session_factory: SessionFactory = worker_session,
    batch_size: int = 50,
) -> DeliveryReport:
    async with session_factory() as session:
        report = await NotificationDeliveryService(session, get_email_sender()).deliver_due(
            batch_size=batch_size
        )
    if report.sent or report.retrying or report.failed:
        logger.info(
            "Notifikasi: %d terkirim, %d dijadwal ulang, %d gagal permanen",
            report.sent,
            report.retrying,
            report.failed,
        )
    return report


# ------------------------------------------------------------------- digest harian


async def run_daily_digests(
    *,
    session_factory: SessionFactory = worker_session,
    now: datetime | None = None,
) -> int:
    async with session_factory() as session:
        sent = await DigestService(session, get_email_sender()).send_daily(now or utcnow())
    logger.info("Digest harian terkirim: %d", sent)
    return sent


@celery_app.task(name="devpulse.send_daily_digests")
def send_daily_digests() -> None:
    asyncio.run(run_daily_digests())



@celery_app.task(name="devpulse.send_notifications")
def send_notifications() -> None:
    asyncio.run(run_delivery())


@celery_app.task(name="devpulse.dispatch_due_checks")
def dispatch_due_checks() -> int:
    return len(asyncio.run(run_dispatch()))
