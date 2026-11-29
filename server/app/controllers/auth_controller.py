"""MOD-01 Controller (MVC Controller Layer): Authentication & User Account Management."""

from fastapi import Request, Response

from app.api.deps import Admin, CurrentUser, Db, client_ip
from app.api.pagination import Page
from app.api.routers import auth_router
from app.models.entities import RoleName
from app.schemas.api import LoginRequest, PasswordChange, TokenResponse
from app.services import auth_service


@auth_router.post("/api/v1/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Db):
    return auth_service.authenticate_user(db, payload, client_ip(request))


@auth_router.post("/api/v1/auth/logout", status_code=204)
def logout(request: Request, db: Db, user: CurrentUser):
    raw_token = request.headers["authorization"][7:]
    auth_service.revoke_session(db, user, raw_token, client_ip(request))
    return Response(status_code=204)


@auth_router.post("/api/v1/auth/change-password", status_code=204)
def change_password(payload: PasswordChange, request: Request, db: Db, user: CurrentUser):
    auth_service.update_user_password(db, user, payload, client_ip(request))
    return Response(status_code=204)


@auth_router.get("/api/v1/me")
def me(user: CurrentUser):
    return auth_service.user_profile_dict(user)


@auth_router.get("/api/v1/users")
def list_users(db: Db, admin: Admin, pagination: Page):
    return auth_service.query_users(db, pagination)


@auth_router.patch("/api/v1/users/{user_id}/role")
def change_user_role(user_id: int, role: RoleName, request: Request, db: Db, admin: Admin):
    return auth_service.update_user_role(db, user_id, role, admin, client_ip(request))


@auth_router.post("/api/v1/users/{user_id}/unlock", status_code=204)
def unlock_user(user_id: int, db: Db, admin: Admin):
    auth_service.unlock_user_account(db, user_id)
    return Response(status_code=204)
