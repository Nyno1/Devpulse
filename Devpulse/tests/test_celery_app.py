from app.worker.celery_app import celery_app
from app.worker.tasks import ping


def test_celery_is_configured_safely() -> None:
    conf = celery_app.conf

    assert conf.task_serializer == "json"
    assert list(conf.accept_content) == ["json"]
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1


def test_visibility_timeout_exceeds_task_time_limit() -> None:
    conf = celery_app.conf

    assert conf.broker_transport_options["visibility_timeout"] > conf.task_time_limit
    assert conf.task_soft_time_limit < conf.task_time_limit


def test_ping_task_is_registered_and_runs() -> None:
    assert "devpulse.ping" in celery_app.tasks
    assert ping.apply().get() == "pong"
