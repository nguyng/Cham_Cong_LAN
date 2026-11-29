"""MOD-01 & MOD-05 Service (Model Layer): System Settings, Admin Record Removal, Audit Logs, and Backups."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.common import audit, now_utc
from app.api.pagination import Pagination, paginated, paginated_rows
from app.core.config import get_settings
from app.models.entities import (
    AttendanceAdjustment,
    AttendanceRecord,
    AuditLog,
    Department,
    Device,
    Employee,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    LoginSession,
    Position,
    RandomCheck,
    RequestStatus,
    Role,
    RoleName,
    SecurityAlert,
    Shift,
    ShiftAssignment,
    SystemSetting,
    User,
)
from app.schemas.api import SettingIn
from app.services.backup import backup_database, restore_database
from app.websocket.manager import manager

settings = get_settings()

ADMIN_REMOVABLE_MODELS = {
    "employees": Employee,
    "departments": Department,
    "positions": Position,
    "shifts": Shift,
    "shift-assignments": ShiftAssignment,
    "attendance": AttendanceRecord,
    "attendance-adjustments": AttendanceAdjustment,
    "leaves": LeaveRequest,
    "leave-types": LeaveType,
    "leave-balances": LeaveBalance,
    "security-alerts": SecurityAlert,
    "random-checks": RandomCheck,
    "devices": Device,
    "users": User,
    "settings": SystemSetting,
}

# Dữ liệu danh mục/tài khoản phải được giữ lại để báo cáo lịch sử không
# mất liên kết. Nút Xóa sẽ lưu trữ các bản ghi này thay vì xóa vật lý.
ADMIN_ARCHIVED_RESOURCES = {
    "employees",
    "departments",
    "positions",
    "shifts",
    "leave-types",
    "users",
}


def query_system_settings(db: Session, pagination: Pagination):
    return paginated(
        db,
        select(SystemSetting).order_by(SystemSetting.key),
        pagination,
        lambda x: {"key": x.key, "value": x.value, "description": x.description},
    )


def upsert_system_setting(
    db: Session, key: str, payload: SettingIn, admin: User, ip: str
) -> dict:
    item = db.get(SystemSetting, key)
    if item:
        before = item.value
        item.value = payload.value
        item.description = payload.description
        item.updated_by = admin.id
    else:
        before = None
        item = SystemSetting(key=key, **payload.model_dump(), updated_by=admin.id)
        db.add(item)
    audit(
        db,
        "SETTING_UPDATED",
        admin,
        ip,
        item,
        before={"value": before},
        after={"value": payload.value},
    )
    db.commit()
    return {"key": key, **payload.model_dump()}


def remove_or_archive_admin_record(
    db: Session, resource: str, identifier: str, admin: User, ip: str
) -> None:
    """Remove an Admin-selected record while preserving required business history."""
    model = ADMIN_REMOVABLE_MODELS.get(resource)
    if model is None:
        raise HTTPException(404, "Chức năng này không hỗ trợ xóa")

    if model is SystemSetting:
        item = db.get(model, identifier)
    else:
        try:
            record_id = int(identifier)
        except ValueError:
            raise HTTPException(400, "Mã bản ghi không hợp lệ") from None
        item = db.get(model, record_id)
    if not item:
        raise HTTPException(404, "Không tìm thấy dữ liệu cần xóa")

    if isinstance(item, User):
        if item.id == admin.id:
            raise HTTPException(409, "Không thể xóa tài khoản Admin đang đăng nhập")
        if item.active and item.role.name == RoleName.ADMIN:
            active_admins = db.scalar(
                select(func.count(User.id))
                .join(Role)
                .where(User.active.is_(True), Role.name == RoleName.ADMIN)
            )
            if active_admins <= 1:
                raise HTTPException(409, "Hệ thống phải còn ít nhất một Admin hoạt động")
    if isinstance(item, Employee) and item.id == admin.employee_id:
        raise HTTPException(409, "Không thể xóa hồ sơ của Admin đang đăng nhập")
    if isinstance(item, Employee):
        open_attendance = db.scalar(
            select(func.count(AttendanceRecord.id)).where(
                AttendanceRecord.employee_id == item.id,
                AttendanceRecord.check_out_at.is_(None),
            )
        )
        if open_attendance:
            raise HTTPException(409, "Nhân viên đang có ca mở; hãy check-out trước khi xóa")
    if isinstance(item, LeaveRequest) and item.status == RequestStatus.APPROVED:
        raise HTTPException(409, "Hãy hủy đơn nghỉ đã duyệt trước khi xóa")
    if isinstance(item, LeaveBalance) and item.used_days:
        raise HTTPException(409, "Quỹ phép đã phát sinh ngày nghỉ nên không thể xóa")

    archived = resource in ADMIN_ARCHIVED_RESOURCES
    before = {"identifier": identifier}
    if archived:
        before["active"] = item.active
        item.active = False
        if isinstance(item, Employee):
            linked_user = db.scalar(select(User).where(User.employee_id == item.id))
            if linked_user:
                linked_user.active = False
                db.query(LoginSession).filter(
                    LoginSession.user_id == linked_user.id,
                    LoginSession.revoked_at.is_(None),
                ).update({LoginSession.revoked_at: now_utc()})
        elif isinstance(item, User):
            db.query(LoginSession).filter(
                LoginSession.user_id == item.id,
                LoginSession.revoked_at.is_(None),
            ).update({LoginSession.revoked_at: now_utc()})
    else:
        db.delete(item)

    audit(
        db,
        "ADMIN_RECORD_ARCHIVED" if archived else "ADMIN_RECORD_DELETED",
        admin,
        ip,
        item,
        before=before,
        after={"active": False} if archived else None,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Dữ liệu đang được bản ghi khác sử dụng. Hãy xóa dữ liệu liên quan trước.",
        ) from None


def query_audit_logs(
    db: Session, pagination: Pagination, limit: int | None = None
):
    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    if limit is not None and pagination.page is None:
        query = query.limit(limit)
    return paginated(
        db,
        query,
        pagination,
        lambda x: {
            "id": x.id,
            "user_id": x.user_id,
            "action": x.action,
            "entity_type": x.entity_type,
            "entity_id": x.entity_id,
            "client_ip": x.client_ip,
            "created_at": x.created_at,
        },
    )


def query_connected_clients(db: Session, pagination: Pagination):
    connection_counts = manager.connection_counts()
    if not connection_counts:
        return paginated_rows([], pagination)
    users = db.scalars(
        select(User).where(User.id.in_(connection_counts)).order_by(User.username)
    ).all()
    rows = [
        {
            "user_id": user.id,
            "username": user.username,
            "role": user.role.name.value,
            "employee_id": user.employee_id,
            "connections": connection_counts[user.id],
        }
        for user in users
    ]
    return paginated_rows(rows, pagination)


def perform_database_backup(db: Session, admin: User, ip: str) -> dict:
    try:
        path = backup_database()
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(500, f"Sao lưu thất bại: {exc}") from exc
    audit(db, "DATABASE_BACKUP", admin, ip, after={"filename": path.name})
    db.commit()
    return {"filename": path.name, "created_at": now_utc()}


def list_database_backups(pagination: Pagination):
    directory = Path(settings.backup_directory).resolve()
    if not directory.exists():
        return paginated_rows([], pagination)
    rows = [
        {
            "filename": path.name,
            "size_bytes": path.stat().st_size,
            "modified_at": datetime.fromtimestamp(path.stat().st_mtime, UTC),
        }
        for path in sorted(directory.glob("attendance_*.sqlite3"), reverse=True)
        if path.is_file()
    ]
    return paginated_rows(rows, pagination)


def perform_database_restore(
    db: Session, filename: str, admin: User, ip: str
) -> dict:
    if Path(filename).name != filename:
        raise HTTPException(400, "Tên tệp không hợp lệ")
    audit(db, "DATABASE_RESTORE_REQUESTED", admin, ip, after={"filename": filename})
    db.commit()
    try:
        restore_database(Path(settings.backup_directory) / filename)
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(500, f"Khôi phục thất bại: {exc}") from exc
    return {"status": "restored", "filename": filename}
