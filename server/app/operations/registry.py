from app.commands import CommandRouter

system_router = CommandRouter("system")
auth_router = CommandRouter("authentication")
organization_router = CommandRouter("organization")
attendance_router = CommandRouter("attendance")
leave_router = CommandRouter("leave")
security_router = CommandRouter("security")
admin_router = CommandRouter("administration")

ALL_ROUTERS = (
    system_router,
    auth_router,
    organization_router,
    attendance_router,
    leave_router,
    security_router,
    admin_router,
)
