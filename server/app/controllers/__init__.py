"""Server MVC Controllers package — registers MOD-01 TCP command handlers on shared routers."""

from app.controllers import admin_reporting_controller, auth_controller

ALL_CONTROLLER_MODULES = (
    auth_controller,
    admin_reporting_controller,
)

__all__ = [
    "ALL_CONTROLLER_MODULES",
    "admin_reporting_controller",
    "auth_controller",
]
