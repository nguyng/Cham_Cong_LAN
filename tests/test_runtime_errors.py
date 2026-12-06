import asyncio
from types import SimpleNamespace

from app.services import runtime
from app.services.server_monitor import ServerMonitor


def test_nonfatal_background_startup_errors_are_visible_and_do_not_escape(monkeypatch):
    monitor = ServerMonitor()
    monkeypatch.setattr(runtime, "server_monitor", monitor)
    monkeypatch.setattr(
        runtime,
        "get_settings",
        lambda: SimpleNamespace(
            environment="production",
            random_check_interval_minutes=10,
            cleanup_interval_hours=24,
        ),
    )

    class FailingScheduler:
        running = False

        def __init__(self, **_kwargs):
            pass

        def add_listener(self, *_args, **_kwargs):
            pass

        def add_job(self, *_args, **_kwargs):
            pass

        def start(self):
            raise RuntimeError("scheduler startup failure")

        def shutdown(self, **_kwargs):
            raise AssertionError("a scheduler that failed to start must not be shut down")

    def fail_discovery():
        raise OSError("discovery unavailable")

    def fail_cleanup():
        raise OSError("cleanup unavailable")

    monkeypatch.setattr(runtime, "AsyncIOScheduler", FailingScheduler)
    monkeypatch.setattr(runtime.discovery_server, "start", fail_discovery)
    monkeypatch.setattr(runtime.discovery_server, "stop", lambda: None)
    monkeypatch.setattr(runtime, "cleanup_expired_records", fail_cleanup)

    async def enter_context():
        async with runtime.background_services_lifespan(
            expire_random_checks=lambda: None,
            run_scheduled_random_check=lambda: None,
        ):
            return monitor.logs_snapshot()

    logs = asyncio.run(enter_context())
    failures = [entry for entry in logs if entry["result_code"] == 500]

    assert {entry["command"] for entry in failures} == {
        "server.discovery.error",
        "server.cleanup.error",
        "server.scheduler.error",
    }
    assert all(entry["response"] for entry in failures)


def test_scheduled_job_failure_is_visible_in_server_log(monkeypatch):
    monitor = ServerMonitor()
    monkeypatch.setattr(runtime, "server_monitor", monitor)
    error = RuntimeError("scheduled database task failed")

    runtime._report_scheduled_job_failure(
        SimpleNamespace(job_id="cleanup-expired-records", exception=error)
    )

    entry = monitor.logs_snapshot()[-1]
    assert entry["command"] == "server.job.cleanup-expired-records.error"
    assert entry["result_code"] == 500
    assert "scheduled database task failed" in entry["response"]
