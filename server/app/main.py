"""In-process command services used by the TCP server and desktop apps."""

from app.services.connection_manager import manager

__all__ = ["manager"]
