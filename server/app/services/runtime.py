import logging
from contextlib import asynccontextmanager

from apscheduler.events import EVENT_JOB_ERROR
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config import get_settings
from app.services.discovery import discovery_server
from app.services.maintenance import cleanup_expired_records
from app.services.server_monitor import server_monitor

logger = logging.getLogger("attendance.server")


def _report_background_failure(command: str, message: str, exc: Exception):
    logger.warning("%s: %s", message, exc, exc_info=True)
    server_monitor.record_system_event(
        command,
        f"{message} Chi tiết: {exc}",
        result_code=500,
    )


def _report_scheduled_job_failure(event):
    error = event.exception or RuntimeError("Không có chi tiết lỗi")
    logger.error(
        "Scheduled task %s failed",
        event.job_id,
        exc_info=(type(error), error, error.__traceback__),
    )
    server_monitor.record_system_event(
        f"server.job.{event.job_id}.error",
        f"Tác vụ nền {event.job_id} gặp lỗi: {error}",
        result_code=500,
    )


@asynccontextmanager
async def background_services_lifespan(
    expire_random_checks=None,
    run_scheduled_random_check=None,
):
    if expire_random_checks is None or run_scheduled_random_check is None:
        from app.operations.application import expire_random_checks, run_scheduled_random_check

    settings = get_settings()
    scheduler = AsyncIOScheduler(timezone="UTC")
    if settings.environment != "test":
        try:
            discovery_server.start()
        except Exception as exc:
            _report_background_failure(
                "server.discovery.error",
                "Không thể khởi động dịch vụ tìm máy chủ; TCP Server vẫn tiếp tục hoạt động.",
                exc,
            )
        try:
            scheduler.add_listener(_report_scheduled_job_failure, EVENT_JOB_ERROR)
            scheduler.add_job(
                expire_random_checks,
                "interval",
                seconds=30,
                id="expire-random-checks",
                replace_existing=True,
            )
            scheduler.add_job(
                run_scheduled_random_check,
                "interval",
                minutes=settings.random_check_interval_minutes,
                jitter=max(1, settings.random_check_interval_minutes * 30),
                id="issue-random-check",
                replace_existing=True,
            )
            scheduler.add_job(
                cleanup_expired_records,
                "interval",
                hours=settings.cleanup_interval_hours,
                id="cleanup-expired-records",
                replace_existing=True,
            )
            try:
                cleanup_expired_records()
            except Exception as exc:
                _report_background_failure(
                    "server.cleanup.error",
                    "Không thể dọn dữ liệu tạm thời khi khởi động; TCP Server vẫn tiếp tục hoạt động.",
                    exc,
                )
            scheduler.start()
        except Exception as exc:
            _report_background_failure(
                "server.scheduler.error",
                "Không thể khởi động tác vụ nền; TCP Server vẫn tiếp tục hoạt động.",
                exc,
            )
    try:
        yield
    finally:
        if settings.environment != "test":
            try:
                if scheduler.running:
                    scheduler.shutdown(wait=False)
            except Exception as exc:
                _report_background_failure(
                    "server.scheduler.stop_error",
                    "Không thể dừng tác vụ nền sạch sẽ.",
                    exc,
                )
            try:
                discovery_server.stop()
            except Exception as exc:
                _report_background_failure(
                    "server.discovery.stop_error",
                    "Không thể dừng dịch vụ tìm máy chủ sạch sẽ.",
                    exc,
                )
