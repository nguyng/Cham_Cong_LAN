"""MOD-01 Controller (MVC Controller Layer): TCP commands for health, settings, audit, clients, and backups."""

from app.commands import CommandResponse, Query, RequestContext
from app.operations.deps import Admin, Db, client_ip
from app.operations.pagination import Page
from app.operations.registry import admin_router, system_router
from app.schemas.commands import SettingIn
from app.services import system_admin_service


@system_router.command("system.health")
def health(db: Db):
    return system_admin_service.health_status(db)


@admin_router.command("settings.list")
def list_settings(db: Db, admin: Admin, pagination: Page):
    return system_admin_service.query_system_settings(db, pagination)


@admin_router.command("admin.records.delete", status_code=204)
def remove_admin_record(
    resource: str,
    identifier: str,
    request: RequestContext,
    db: Db,
    admin: Admin,
):
    system_admin_service.remove_admin_record(
        db, resource, identifier, admin, client_ip(request)
    )
    return CommandResponse(status_code=204)


@admin_router.command("settings.update")
def update_setting(
    key: str,
    payload: SettingIn,
    request: RequestContext,
    db: Db,
    admin: Admin,
):
    return system_admin_service.upsert_system_setting(
        db, key, payload, admin, client_ip(request)
    )


@admin_router.command("audit_logs.list")
def audit_logs(
    db: Db,
    admin: Admin,
    pagination: Page,
    limit: int | None = Query(default=None, ge=1, le=1000),
):
    return system_admin_service.query_audit_logs(db, pagination, limit)


@admin_router.command("clients.list")
def connected_clients(db: Db, admin: Admin, pagination: Page):
    return system_admin_service.query_connected_clients(db, pagination)


@admin_router.command("admin.backup")
def create_backup(request: RequestContext, db: Db, admin: Admin):
    return system_admin_service.perform_database_backup(db, admin, client_ip(request))


@admin_router.command("admin.backups.list")
def list_backups(admin: Admin, pagination: Page):
    return system_admin_service.list_database_backups(pagination)


@admin_router.command("admin.restore")
def restore_backup(filename: str, request: RequestContext, db: Db, admin: Admin):
    return system_admin_service.perform_database_restore(
        db, filename, admin, client_ip(request)
    )
