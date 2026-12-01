"""Server MVC Controllers package — maps client HTTP/WebSocket requests to Model/Service operations."""

from app.controllers import (
    admin_reporting_controller,
    attendance_controller,
    auth_controller,
    leave_controller,
    organization_controller,
    security_controller,
)

ALL_CONTROLLER_MODULES = (
    auth_controller,
    organization_controller,
    attendance_controller,
    leave_controller,
    security_controller,
    admin_reporting_controller,
)

__all__ = [
    "ALL_CONTROLLER_MODULES",
    "admin_reporting_controller",
    "attendance_controller",
    "auth_controller",
    "leave_controller",
    "organization_controller",
    "security_controller",
]
