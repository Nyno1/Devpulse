from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

_settings = get_settings()

celery_app = Celery(
    "devpulse",
    broker=_settings.celery_broker_url or _settings.redis_url,
    include=["app.worker.tasks"],
)

celery_app.conf.update(
    # Hanya JSON: pickle bisa mengeksekusi kode kalau broker disusupi.
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Hasil task tidak dipakai (data ada di database), jadi tidak perlu result backend.
    task_ignore_result=True,
    # Task baru dianggap selesai setelah dijalankan: kalau worker mati di tengah jalan,
    # task diantrekan ulang. Aman karena satu pengecekan ganda tidak merusak data.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Ambil satu task sekali waktu supaya task lambat tidak menahan task lain.
    worker_prefetch_multiplier=1,
    task_time_limit=120,
    task_soft_time_limit=90,
    broker_connection_retry_on_startup=True,
    # Harus lebih besar dari task_time_limit, kalau tidak task yang masih berjalan
    # bisa diantrekan ulang oleh Redis dan jalan dobel.
    broker_transport_options={"visibility_timeout": 300},
)

celery_app.conf.beat_schedule = {
    "dispatch-due-checks": {
        "task": "devpulse.dispatch_due_checks",
        "schedule": float(_settings.scheduler_tick_seconds),
        # Tick yang tidak sempat diproses (worker mati) dibuang, bukan ditumpuk.
        "options": {"expires": float(_settings.scheduler_tick_seconds)},
    },
    "send-notifications": {
        "task": "devpulse.send_notifications",
        "schedule": 30.0,
        "options": {"expires": 30.0},
    },
    "send-daily-digests": {
        "task": "devpulse.send_daily_digests",
        "schedule": crontab(hour=1, minute=0),  # 01:00 UTC = 08:00 WIB
    },
}
