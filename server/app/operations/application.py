"""TCP command registry assembly; registers MOD-01 controllers onto shared CommandRouters."""

from app.controllers import ALL_CONTROLLER_MODULES
from app.operations.registry import ALL_ROUTERS
from app.services.system_admin_service import ADMIN_REMOVABLE_MODELS

DOMAIN_ROUTE_MODULES = ALL_CONTROLLER_MODULES

COMMAND_HANDLERS = tuple(
    handler
    for command_router in ALL_ROUTERS
    for handler in command_router.handlers
)

__all__ = [
    "ADMIN_REMOVABLE_MODELS",
    "COMMAND_HANDLERS",
    "DOMAIN_ROUTE_MODULES",
]
