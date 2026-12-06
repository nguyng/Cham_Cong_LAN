"""Server MVC Controllers package — registers TCP command handlers on shared routers."""

from app.controllers import (
    admin_reporting_controller,
    auth_controller,
    organization_controller,
)

ALL_CONTROLLER_MODULES = (
    auth_controller,
    organization_controller,
    admin_reporting_controller,
)

__all__ = [
    "ALL_CONTROLLER_MODULES",
    "admin_reporting_controller",
    "auth_controller",
    "organization_controller",
]
