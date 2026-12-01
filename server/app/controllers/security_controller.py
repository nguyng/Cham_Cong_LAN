"""MOD-04 & MOD-01 Controller (MVC Controller Layer): Live WebSocket, Random Checks, Alerts & Notifications."""

from datetime import UTC

import jwt
from fastapi import Request, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.common import enforce_employee_scope, now_utc
from app.api.deps import CurrentUser, Db, Manager, client_ip
from app.api.pagination import Page
from app.api.routers import security_router
from app.core.security import decode_token, hash_token
from app.database.session import SessionLocal
from app.models.entities import LoginSession, User
from app.schemas.api import RandomCheckResponse, ReviewIn
from app.services import security_service
from app.websocket.manager import manager


@security_router.post("/api/v1/random-checks/{employee_id:int}", status_code=201)
async def trigger_random_check(employee_id: int, db: Db, reviewer: Manager):
    enforce_employee_scope(db, reviewer, employee_id)
    item = await security_service.issue_random_check(db, employee_id)
    return {"id": item.id, "expires_at": item.expires_at, "status": item.result}


@security_router.post("/api/v1/random-checks/respond")
def respond_random_check(
    payload: RandomCheckResponse, request: Request, db: Db, user: CurrentUser
):
    return security_service.verify_random_check_response(
        db, payload, user, client_ip(request)
    )


@security_router.get("/api/v1/random-checks")
def list_random_checks(
    db: Db, user: CurrentUser, pagination: Page, employee_id: int | None = None
):
    return security_service.query_random_checks(db, user, pagination, employee_id)


@security_router.get("/api/v1/security-alerts")
def list_alerts(db: Db, reviewer: Manager, pagination: Page, status: str | None = None):
    return security_service.query_security_alerts(db, reviewer, pagination, status)


@security_router.post("/api/v1/security-alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, payload: ReviewIn, db: Db, reviewer: Manager):
    return security_service.resolve_security_alert(db, alert_id, payload, reviewer)


@security_router.get("/api/v1/notifications")
def notifications(db: Db, user: CurrentUser, pagination: Page):
    return security_service.query_user_notifications(db, user, pagination)


@security_router.post("/api/v1/notifications/{notification_id}/read", status_code=204)
def mark_notification_read(notification_id: int, db: Db, user: CurrentUser):
    security_service.mark_user_notification_read(db, notification_id, user)
    return Response(status_code=204)


@security_router.websocket("/api/v1/ws")
async def websocket_endpoint(websocket: WebSocket):
    authorization = websocket.headers.get("authorization", "")
    scheme, _, credentials = authorization.partition(" ")
    token = credentials if scheme.lower() == "bearer" and credentials else None
    if not token:
        await websocket.close(code=4401)
        return
    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
        session_id = payload["sid"]
    except (jwt.PyJWTError, KeyError, ValueError):
        await websocket.close(code=4401)
        return
    with SessionLocal() as db:
        session = db.scalar(
            select(LoginSession).where(
                LoginSession.id == session_id,
                LoginSession.user_id == user_id,
                LoginSession.token_hash == hash_token(token),
                LoginSession.revoked_at.is_(None),
            )
        )
        if not session:
            await websocket.close(code=4401)
            return
        user = db.get(User, user_id)
        if (
            not user
            or not user.active
            or session.expires_at.replace(tzinfo=UTC) <= now_utc()
        ):
            await websocket.close(code=4401)
            return
    await manager.connect(user_id, websocket)
    try:
        await websocket.send_json({"type": "connected", "server_time": now_utc().isoformat()})
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(user_id, websocket)
