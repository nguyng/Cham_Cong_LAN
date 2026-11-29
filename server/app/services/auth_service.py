"""MOD-01 Service (Model Layer): Authentication, session lifecycle, and user account management."""

from datetime import UTC, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import audit, employee_dict, now_utc, protect_admin_continuity
from app.api.pagination import Pagination, paginated
from app.core.security import (
    create_access_token,
    decode_token,
    hash_password,
    hash_token,
    new_session_id,
    verify_password,
)
from app.models.entities import LoginSession, Role, RoleName, SecurityAlert, User
from app.schemas.api import LoginRequest, PasswordChange, TokenResponse


def authenticate_user(db: Session, payload: LoginRequest, ip: str) -> TokenResponse:
    user = db.scalar(select(User).where(User.username == payload.username))
    now = now_utc()
    locked = user and user.locked_until and user.locked_until.replace(tzinfo=UTC) > now
    if locked:
        audit(db, "LOGIN_LOCKED", user, ip)
        db.commit()
        raise HTTPException(423, "Tài khoản đang bị khóa tạm thời")
    if not user or not user.active or not verify_password(payload.password, user.password_hash):
        if user:
            user.failed_login_count += 1
            if user.failed_login_count >= 5:
                user.locked_until = now + timedelta(minutes=15)
                user.failed_login_count = 0
        audit(db, "LOGIN_FAILED", user, ip, after={"username": payload.username})
        db.commit()
        raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng")
    user.failed_login_count = 0
    user.locked_until = None
    session_id = new_session_id()
    token, expires_at = create_access_token(user.id, user.role.name.value, session_id)
    active_sessions = db.scalar(
        select(func.count(LoginSession.id)).where(
            LoginSession.user_id == user.id,
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > now,
        )
    )
    if active_sessions:
        db.add(
            SecurityAlert(
                employee_id=user.employee_id,
                alert_type="CONCURRENT_LOGIN",
                description="Phát hiện nhiều phiên đăng nhập đồng thời; cần kiểm tra trước khi kết luận",
                evidence={"ip": ip, "active_sessions": active_sessions},
            )
        )
    db.add(
        LoginSession(
            id=session_id,
            user_id=user.id,
            token_hash=hash_token(token),
            client_ip=ip,
            device_fingerprint=payload.device_fingerprint,
            expires_at=expires_at,
            last_seen_at=now,
        )
    )
    audit(db, "LOGIN_SUCCESS", user, ip)
    db.commit()
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        role=user.role.name.value,
        user_id=user.id,
        employee_id=user.employee_id,
    )


def revoke_session(db: Session, user: User, raw_token: str, ip: str) -> None:
    session_id = decode_token(raw_token)["sid"]
    session = db.get(LoginSession, session_id)
    if session:
        session.revoked_at = now_utc()
    audit(db, "LOGOUT", user, ip)
    db.commit()


def update_user_password(db: Session, user: User, payload: PasswordChange, ip: str) -> None:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(400, "Mật khẩu hiện tại không đúng")
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = now_utc()
    db.query(LoginSession).filter(
        LoginSession.user_id == user.id, LoginSession.revoked_at.is_(None)
    ).update({LoginSession.revoked_at: now_utc()})
    audit(db, "PASSWORD_CHANGED", user, ip)
    db.commit()


def user_profile_dict(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role.name.value,
        "employee": employee_dict(user.employee) if user.employee else None,
    }


def query_users(db: Session, pagination: Pagination):
    return paginated(
        db,
        select(User).order_by(User.username),
        pagination,
        lambda x: {
            "id": x.id,
            "username": x.username,
            "role": x.role.name.value,
            "employee_id": x.employee_id,
            "active": x.active,
            "locked_until": x.locked_until,
        },
    )


def update_user_role(
    db: Session, user_id: int, role: RoleName, admin: User, ip: str
) -> dict:
    item = db.get(User, user_id)
    target_role = db.scalar(select(Role).where(Role.name == role))
    if not item or not target_role:
        raise HTTPException(404, "Không tìm thấy tài khoản hoặc vai trò")
    if item.role.name != role and item.role.name == RoleName.ADMIN:
        protect_admin_continuity(db, item, admin)
    before = {"role": item.role.name.value}
    item.role_id = target_role.id
    if before["role"] != role.value:
        db.query(LoginSession).filter(
            LoginSession.user_id == item.id,
            LoginSession.revoked_at.is_(None),
        ).update({LoginSession.revoked_at: now_utc()})
    audit(db, "USER_ROLE_CHANGED", admin, ip, item, before, {"role": role.value})
    db.commit()
    return {"id": item.id, "role": role.value}


def unlock_user_account(db: Session, user_id: int) -> None:
    item = db.get(User, user_id)
    if not item:
        raise HTTPException(404, "Không tìm thấy tài khoản")
    item.failed_login_count = 0
    item.locked_until = None
    db.commit()
