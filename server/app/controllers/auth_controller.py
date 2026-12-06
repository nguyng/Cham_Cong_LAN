"""MOD-01 Controller (MVC Controller Layer): TCP commands for authentication and account management."""

from app.commands import CommandResponse, RequestContext
from app.models.entities import RoleName
from app.operations.deps import Admin, CurrentUser, Db, client_ip
from app.operations.pagination import Page
from app.operations.registry import auth_router
from app.schemas.commands import LoginRequest, PasswordChange
from app.services import auth_service


@auth_router.command("auth.login")
def login(payload: LoginRequest, request: RequestContext, db: Db):
    return auth_service.authenticate_user(db, payload, client_ip(request))


@auth_router.command("auth.logout", status_code=204)
def logout(request: RequestContext, db: Db, user: CurrentUser):
    raw_token = request.headers["authorization"][7:]
    auth_service.revoke_session(db, user, raw_token, client_ip(request))
    return CommandResponse(status_code=204)


@auth_router.command("auth.change_password", status_code=204)
def change_password(
    payload: PasswordChange, request: RequestContext, db: Db, user: CurrentUser
):
    auth_service.update_user_password(db, user, payload, client_ip(request))
    return CommandResponse(status_code=204)


@auth_router.command("me.get")
def me(user: CurrentUser):
    return auth_service.user_profile_dict(user)


@auth_router.command("users.list")
def list_users(
    db: Db, admin: Admin, pagination: Page, active: bool | None = True
):
    return auth_service.query_users(db, admin, pagination, active)


@auth_router.command("users.role.update")
def change_user_role(
    user_id: int,
    role: RoleName,
    request: RequestContext,
    db: Db,
    admin: Admin,
):
    return auth_service.update_user_role(db, user_id, role, admin, client_ip(request))


@auth_router.command("users.unlock", status_code=204)
def unlock_user(user_id: int, db: Db, admin: Admin):
    auth_service.unlock_user_account(db, user_id, admin)
    return CommandResponse(status_code=204)
