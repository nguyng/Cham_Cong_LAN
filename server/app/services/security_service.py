"""MOD-04 & MOD-01 Service (Model Layer): Random Checks, Security Alerts, and Notifications."""

import secrets
from datetime import UTC, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import employee_identity, enforce_employee_scope, ensure_employee, now_utc
from app.api.pagination import Pagination, paginated
from app.core.config import get_settings
from app.core.security import hash_token
from app.database.session import SessionLocal
from app.models.entities import (
    AttendanceRecord,
    Employee,
    Notification,
    RandomCheck,
    RoleName,
    SecurityAlert,
    User,
)
from app.schemas.api import RandomCheckResponse, ReviewIn
from app.websocket.manager import manager

settings = get_settings()


async def expire_random_checks() -> None:
    with SessionLocal() as db:
        checks = db.scalars(
            select(RandomCheck).where(
                RandomCheck.result == "PENDING", RandomCheck.expires_at < now_utc()
            )
        ).all()
        for check in checks:
            check.result = "UNVERIFIED"
            db.add(
                SecurityAlert(
                    employee_id=check.employee_id,
                    alert_type="RANDOM_CHECK_MISSED",
                    description="Nhân viên không phản hồi Random Check đúng hạn; cần Manager xem xét",
                    evidence={"random_check_id": check.id},
                )
            )
        db.commit()
        if checks:
            await manager.broadcast({"type": "security_alerts_updated"})


async def issue_random_check(db: Session, employee_id: int) -> RandomCheck:
    user = db.scalar(select(User).where(User.employee_id == employee_id, User.active.is_(True)))
    if not user:
        raise HTTPException(404, "Không tìm thấy tài khoản nhân viên")
    open_attendance = db.scalar(
        select(AttendanceRecord)
        .where(
            AttendanceRecord.employee_id == employee_id,
            AttendanceRecord.check_out_at.is_(None),
        )
        .order_by(AttendanceRecord.check_in_at.desc())
    )
    if not open_attendance:
        raise HTTPException(409, "Nhân viên chưa check-in hoặc đã check-out")
    raw = secrets.token_urlsafe(32)
    now = now_utc()
    item = RandomCheck(
        employee_id=employee_id,
        attendance_id=open_attendance.id,
        challenge_token_hash=hash_token(raw),
        sent_at=now,
        expires_at=now + timedelta(seconds=settings.random_check_response_seconds),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    await manager.send_user(
        user.id,
        {
            "type": "random_check",
            "id": item.id,
            "challenge_token": raw,
            "expires_at": item.expires_at.isoformat(),
        },
    )
    return item


async def run_scheduled_random_check() -> None:
    """Select one checked-in employee; missed checks only create reviewable alerts."""
    with SessionLocal() as db:
        cutoff = now_utc() - timedelta(minutes=settings.random_check_interval_minutes)
        recent_employee_ids = select(RandomCheck.employee_id).where(RandomCheck.sent_at >= cutoff)
        candidates = db.scalars(
            select(AttendanceRecord.employee_id).where(
                AttendanceRecord.check_out_at.is_(None),
                AttendanceRecord.employee_id.not_in(recent_employee_ids),
            )
        ).all()
        if not candidates:
            return
        await issue_random_check(db, secrets.choice(candidates))


def verify_random_check_response(
    db: Session, payload: RandomCheckResponse, user: User, ip: str
) -> dict:
    item = db.scalar(
        select(RandomCheck).where(
            RandomCheck.employee_id == user.employee_id,
            RandomCheck.challenge_token_hash == hash_token(payload.challenge_token),
            RandomCheck.result == "PENDING",
        )
    )
    if not item:
        raise HTTPException(404, "Yêu cầu xác minh không hợp lệ")
    now = now_utc()
    if item.expires_at.replace(tzinfo=UTC) < now:
        item.result = "UNVERIFIED"
        db.add(
            SecurityAlert(
                employee_id=item.employee_id,
                alert_type="RANDOM_CHECK_MISSED",
                description="Nhân viên phản hồi Random Check sau thời hạn; cần Manager xem xét",
                evidence={"random_check_id": item.id},
            )
        )
        db.commit()
        raise HTTPException(410, "Yêu cầu xác minh đã hết hạn")
    item.responded_at = now
    item.response_ip = ip
    item.result = "VERIFIED"
    db.commit()
    return {"id": item.id, "result": item.result}


def query_random_checks(
    db: Session, user: User, pagination: Pagination, employee_id: int | None = None
):
    query = select(RandomCheck)
    if user.role.name == RoleName.EMPLOYEE:
        query = query.where(RandomCheck.employee_id == user.employee_id)
    elif user.role.name == RoleName.MANAGER:
        query = query.join(Employee).where(
            Employee.department_id == ensure_employee(user).department_id
        )
    if employee_id:
        if user.role.name == RoleName.EMPLOYEE and employee_id != user.employee_id:
            raise HTTPException(403, "Không được xem xác minh của người khác")
        query = query.where(RandomCheck.employee_id == employee_id)
    return paginated(
        db,
        query.order_by(RandomCheck.sent_at.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "employee_id": x.employee_id,
            **employee_identity(db, x.employee_id),
            "sent_at": x.sent_at,
            "expires_at": x.expires_at,
            "responded_at": x.responded_at,
            "result": x.result,
            "response_ip": x.response_ip,
        },
    )


def query_security_alerts(
    db: Session, reviewer: User, pagination: Pagination, status: str | None = None
):
    query = select(SecurityAlert)
    if reviewer.role.name == RoleName.MANAGER:
        query = query.join(Employee).where(
            Employee.department_id == ensure_employee(reviewer).department_id
        )
    if status:
        query = query.where(SecurityAlert.status == status)
    return paginated(
        db,
        query.order_by(SecurityAlert.created_at.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "employee_id": x.employee_id,
            **employee_identity(db, x.employee_id),
            "type": x.alert_type,
            "severity": x.severity,
            "description": x.description,
            "evidence": x.evidence,
            "status": x.status,
            "created_at": x.created_at,
        },
    )


def resolve_security_alert(
    db: Session, alert_id: int, payload: ReviewIn, reviewer: User
) -> dict:
    item = db.get(SecurityAlert, alert_id)
    if not item:
        raise HTTPException(404, "Không tìm thấy cảnh báo")
    if item.employee_id:
        enforce_employee_scope(db, reviewer, item.employee_id)
    elif reviewer.role.name == RoleName.MANAGER:
        raise HTTPException(403, "Cảnh báo hệ thống chỉ dành cho Admin")
    item.status = "CONFIRMED" if payload.approve else "DISMISSED"
    item.resolved_by = reviewer.id
    item.resolution_note = payload.note
    item.resolved_at = now_utc()
    db.commit()
    return {"id": item.id, "status": item.status}


def query_user_notifications(db: Session, user: User, pagination: Pagination):
    return paginated(
        db,
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "title": x.title,
            "message": x.message,
            "category": x.category,
            "read_at": x.read_at,
            "created_at": x.created_at,
        },
    )


def mark_user_notification_read(db: Session, notification_id: int, user: User) -> None:
    item = db.get(Notification, notification_id)
    if not item or item.user_id != user.id:
        raise HTTPException(404, "Không tìm thấy thông báo")
    item.read_at = now_utc()
    db.commit()
