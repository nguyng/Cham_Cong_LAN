"""MOD-05 & MOD-01 Controller (MVC Controller Layer): Payroll, Reporting, Dashboard, Settings, Audit & Backups."""

from fastapi import Query, Request, Response
from sqlalchemy import select

from app.api.common import now_utc
from app.api.deps import Admin, Db, client_ip
from app.api.pagination import Page
from app.api.routers import admin_router, system_router
from app.api.routes.reporting import (
    attendance_report,
    dashboard,
    export_excel,
    export_pdf,
    payroll_summary,
    report_rows,
    scoped_report_filters,
    update_payroll_profile,
)
from app.schemas.api import SettingIn
from app.services import system_admin_service


@system_router.get("/api/v1/health")
def health(db: Db):
    db.execute(select(1))
    return {"status": "ok", "server_time": now_utc(), "version": "1.0.0"}


@admin_router.get("/api/v1/settings")
def list_settings(db: Db, admin: Admin, pagination: Page):
    return system_admin_service.query_system_settings(db, pagination)


@admin_router.put("/api/v1/settings/{key}")
def update_setting(key: str, payload: SettingIn, request: Request, db: Db, admin: Admin):
    return system_admin_service.upsert_system_setting(
        db, key, payload, admin, client_ip(request)
    )


@admin_router.delete("/api/v1/admin/records/{resource}", status_code=204)
def remove_admin_record(
    resource: str,
    identifier: str,
    request: Request,
    db: Db,
    admin: Admin,
):
    system_admin_service.remove_or_archive_admin_record(
        db, resource, identifier, admin, client_ip(request)
    )
    return Response(status_code=204)


@admin_router.get("/api/v1/audit-logs")
def audit_logs(
    db: Db,
    admin: Admin,
    pagination: Page,
    limit: int | None = Query(default=None, ge=1, le=1000),
):
    return system_admin_service.query_audit_logs(db, pagination, limit)


@admin_router.get("/api/v1/clients")
def connected_clients(db: Db, admin: Admin, pagination: Page):
    return system_admin_service.query_connected_clients(db, pagination)


@admin_router.post("/api/v1/admin/backup")
def create_backup(request: Request, db: Db, admin: Admin):
    return system_admin_service.perform_database_backup(db, admin, client_ip(request))


@admin_router.get("/api/v1/admin/backups")
def list_backups(admin: Admin, pagination: Page):
    return system_admin_service.list_database_backups(pagination)


@admin_router.post("/api/v1/admin/restore/{filename}")
def restore_backup(filename: str, request: Request, db: Db, admin: Admin):
    return system_admin_service.perform_database_restore(
        db, filename, admin, client_ip(request)
    )


__all__ = [
    "attendance_report",
    "audit_logs",
    "connected_clients",
    "create_backup",
    "dashboard",
    "export_excel",
    "export_pdf",
    "health",
    "list_backups",
    "list_settings",
    "payroll_summary",
    "remove_admin_record",
    "report_rows",
    "restore_backup",
    "scoped_report_filters",
    "update_payroll_profile",
    "update_setting",
]
