from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable

from pydantic import Field


class CommandError(Exception):
    def __init__(self, status_code: int, detail: str, headers: dict | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers or {}


class RequestContext:
    def __init__(
        self,
        client_address: tuple[str, int],
        headers: dict[str, str] | None = None,
    ):
        self.client = SimpleNamespace(host=client_address[0], port=client_address[1])
        self.headers = {key.lower(): value for key, value in (headers or {}).items()}


class CommandResponse:
    def __init__(
        self,
        content: bytes = b"",
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        media_type: str | None = None,
    ):
        self.status_code = status_code
        self.body = content
        self.headers = dict(headers or {})
        if media_type:
            self.headers.setdefault("content-type", media_type)


@dataclass(frozen=True)
class Dependency:
    dependency: Callable | None = None


def Depends(dependency: Callable | None = None) -> Dependency:
    return Dependency(dependency)


def Query(default=None, **constraints):
    return Field(default=default, **constraints)


def Header(default=None, **constraints):
    return Field(default=default, **constraints)


@dataclass(frozen=True)
class CommandHandler:
    command: str
    endpoint: Callable
    status_code: int = 200


@dataclass
class CommandRouter:
    name: str
    handlers: list[CommandHandler] = field(default_factory=list)

    def command(self, command: str, **options):
        def decorator(endpoint):
            self.handlers.append(
                CommandHandler(
                    command=command,
                    endpoint=endpoint,
                    status_code=options.get("status_code", 200),
                )
            )
            return endpoint

        return decorator
