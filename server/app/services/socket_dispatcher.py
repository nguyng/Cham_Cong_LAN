import asyncio
import inspect
import json
import logging
import re
import secrets
from typing import Annotated, get_args, get_origin

from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo
from pydantic_core import to_jsonable_python
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.commands import CommandError, CommandHandler, CommandResponse, Dependency, RequestContext
from app.database.session import SessionLocal
from app.models.entities import User
from app.operations.application import COMMAND_HANDLERS
from app.operations.deps import current_user
from app.operations.pagination import Pagination
from socket_protocol import COMMANDS, ProtocolError

logger = logging.getLogger("attendance.server")
_COMMAND_DEFINITIONS = {
    command: (method, path) for method, path, command in COMMANDS
}
_HANDLERS = {
    handler.command: handler for handler in COMMAND_HANDLERS
}


def _type_and_metadata(annotation):
    if get_origin(annotation) is Annotated:
        values = get_args(annotation)
        return values[0], values[1:]
    return annotation, ()


def _validate(annotation, value, field_info: FieldInfo | None = None):
    if field_info is not None and field_info.metadata:
        annotation = Annotated[annotation, *field_info.metadata]
    return TypeAdapter(annotation).validate_python(value)


def _resolve_parameter(
    parameter: inspect.Parameter,
    path_arguments: dict,
    query_arguments: dict,
    body_value,
    request: RequestContext,
    db: Session,
    token: str | None,
):
    annotation, metadata = _type_and_metadata(parameter.annotation)
    if parameter.name == "db" or annotation is Session:
        return db
    if parameter.name == "request":
        return request
    if annotation is User:
        dependency = next(
            (item for item in metadata if isinstance(item, Dependency)), None
        )
        if dependency is None:
            raise RuntimeError(f"Unregistered command dependency: {parameter.name}")
        authorization = f"Bearer {token}" if token else None
        if dependency.dependency is current_user:
            return current_user(db, authorization)
        user = current_user(db, authorization)
        return dependency.dependency(user)
    if annotation is Pagination:
        page = query_arguments.get("page")
        page_size = query_arguments.get("page_size", 50)
        pagination = Pagination(
            page=_validate(int | None, page) if page is not None else None,
            page_size=_validate(int, page_size),
        )
        if pagination.page is not None and pagination.page < 1:
            raise ValueError("page must be at least 1")
        if not 1 <= pagination.page_size <= 200:
            raise ValueError("page_size must be between 1 and 200")
        return pagination
    if inspect.isclass(annotation) and issubclass(annotation, BaseModel):
        if body_value is None:
            body_value = {}
        return annotation.model_validate(body_value)
    field_info = None
    if parameter.name in path_arguments:
        value = path_arguments[parameter.name]
    elif parameter.name in query_arguments:
        value = query_arguments[parameter.name]
        if isinstance(value, list) and get_origin(annotation) is not list:
            value = value[-1] if value else None
    elif parameter.default is not inspect.Parameter.empty:
        if isinstance(parameter.default, FieldInfo):
            field_info = parameter.default
            value = field_info.default
            if value is ...:
                raise ValueError(f"Missing required argument: {parameter.name}")
        else:
            value = parameter.default
    else:
        raise ValueError(f"Missing required argument: {parameter.name}")
    if field_info is None and isinstance(parameter.default, FieldInfo):
        field_info = parameter.default
    if value is None and get_origin(annotation) is not None:
        return None
    return _validate(annotation, value, field_info)


def _response(
    status_code: int,
    body: bytes = b"",
    headers: list[tuple[str, str]] | None = None,
) -> tuple[dict, bytes]:
    return (
        {
            "kind": "result",
            "result_code": status_code,
            "metadata": headers or [],
        },
        body,
    )


def _error_response(status_code: int, detail: str, errors=None):
    payload = {"detail": detail}
    if errors is not None:
        payload["errors"] = errors
    body = json.dumps(
        to_jsonable_python(payload),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return _response(
        status_code,
        body,
        [("content-type", "application/json; charset=utf-8")],
    )


def _format_command_error(exc: CommandError):
    if exc.status_code == 404:
        detail = "Không tìm thấy dữ liệu hoặc lệnh yêu cầu."
    elif exc.status_code == 405:
        detail = "Thao tác không được hỗ trợ."
    elif isinstance(exc.detail, str):
        detail = exc.detail
    else:
        detail = "Không thể hoàn tất thao tác. Vui lòng thử lại."
    return _error_response(exc.status_code, detail)


def _format_validation_error(exc: ValidationError):
    errors = exc.errors(include_url=False, include_context=False)
    fields = []
    for error in errors:
        location = ".".join(
            str(part) for part in error.get("loc", ()) if part not in {"body", "query", "path"}
        )
        error_type = str(error.get("type", ""))
        message = error.get("msg", "không hợp lệ")
        if isinstance(message, str):
            message = message.removeprefix("Value error, ").strip()
        if error_type == "missing":
            message = "Thiếu thông tin bắt buộc"
        elif error_type in {"int_parsing", "decimal_parsing", "float_parsing", "bool_parsing"}:
            message = "Giá trị số hoặc kiểu dữ liệu không hợp lệ"
        elif error_type in {"date_parsing", "datetime_parsing", "time_parsing"}:
            message = "Ngày hoặc giờ không hợp lệ"
        elif error_type in {"enum", "literal_error"}:
            message = "Giá trị đã chọn không hợp lệ"
        fields.append(f"{location}: {message}" if location else str(message))
    detail = "Dữ liệu không hợp lệ: " + "; ".join(fields or ["vui lòng kiểm tra lại"])
    return _error_response(422, detail, errors)


def _decode_body(body: bytes):
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProtocolError("Command payload must contain valid JSON") from None


def _resolve_arguments(
    handler: CommandHandler,
    command: str,
    path_arguments: dict,
    query_arguments: dict,
    body_value,
    client_address: tuple[str, int],
    token: str | None,
    db: Session,
):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    request = RequestContext(client_address, headers)
    return {
        parameter.name: _resolve_parameter(
            parameter,
            path_arguments,
            query_arguments,
            body_value,
            request,
            db,
            token,
        )
        for parameter in inspect.signature(handler.endpoint).parameters.values()
    }


def _encode_result(handler: CommandHandler, result):
    if isinstance(result, CommandResponse):
        headers = [(key, value) for key, value in result.headers.items()]
        return _response(result.status_code, result.body or b"", headers)
    response_body = json.dumps(
        to_jsonable_python(result),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return _response(
        handler.status_code or 200,
        response_body,
        [("content-type", "application/json; charset=utf-8")],
    )


def _execute_sync(
    handler: CommandHandler,
    command: str,
    path_arguments: dict,
    query_arguments: dict,
    body: bytes,
    client_address: tuple[str, int],
    token: str | None,
):
    body_value = _decode_body(body)
    with SessionLocal() as db:
        arguments = _resolve_arguments(
            handler,
            command,
            path_arguments,
            query_arguments,
            body_value,
            client_address,
            token,
            db,
        )
        result = handler.endpoint(**arguments)
    return _encode_result(handler, result)


async def _execute_async(
    handler: CommandHandler,
    command: str,
    path_arguments: dict,
    query_arguments: dict,
    body: bytes,
    client_address: tuple[str, int],
    token: str | None,
):
    body_value = _decode_body(body)
    with SessionLocal() as db:
        arguments = _resolve_arguments(
            handler,
            command,
            path_arguments,
            query_arguments,
            body_value,
            client_address,
            token,
            db,
        )
        result = await handler.endpoint(**arguments)
    return _encode_result(handler, result)


async def dispatch_command(
    message: dict,
    body: bytes,
    client_address: tuple[str, int],
) -> tuple[dict, bytes]:
    command = message.get("command")
    arguments = message.get("arguments", {})
    credentials = message.get("credentials", {})
    if (
        not isinstance(command, str)
        or command not in _COMMAND_DEFINITIONS
        or not isinstance(arguments, dict)
        or not isinstance(credentials, dict)
    ):
        raise ProtocolError("Invalid command packet")
    path_arguments = arguments.get("path", {})
    query_arguments = arguments.get("query", {})
    token = credentials.get("token")
    if (
        not isinstance(path_arguments, dict)
        or not all(isinstance(key, str) and isinstance(value, str) for key, value in path_arguments.items())
        or not isinstance(query_arguments, dict)
        or not all(isinstance(key, str) for key in query_arguments)
        or (token is not None and not isinstance(token, str))
    ):
        raise ProtocolError("Invalid command arguments")
    method, path = _COMMAND_DEFINITIONS[command]
    required_path_arguments = set(
        re.findall(r"\{([a-zA-Z_]\w*)(?::[a-zA-Z_]+)?\}", path)
    )
    if set(path_arguments) != required_path_arguments:
        raise ProtocolError("Invalid command path arguments")
    handler = _HANDLERS.get(command)
    if handler is None:
        raise RuntimeError(f"Socket command has no business handler: {command}")
    try:
        if inspect.iscoroutinefunction(handler.endpoint):
            return await _execute_async(
                handler,
                command,
                path_arguments,
                query_arguments,
                body,
                client_address,
                token,
            )
        return await asyncio.to_thread(
            _execute_sync,
            handler,
            command,
            path_arguments,
            query_arguments,
            body,
            client_address,
            token,
        )
    except CommandError as exc:
        return _format_command_error(exc)
    except ValidationError as exc:
        return _format_validation_error(exc)
    except ProtocolError:
        raise
    except ValueError as exc:
        return _error_response(422, str(exc))
    except SQLAlchemyError:
        raise
    except Exception:
        error_id = secrets.token_hex(4).upper()
        logger.exception("Unhandled socket command error id=%s command=%s", error_id, command)
        return _error_response(
            500,
            "Hệ thống đang gặp sự cố. Vui lòng thử lại sau.",
        )
