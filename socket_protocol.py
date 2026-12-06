import asyncio
import json
import re
import socket
import struct
from typing import Any
from urllib.parse import unquote

HEADER_LIMIT = 1024 * 1024
PAYLOAD_LIMIT = 64 * 1024 * 1024
_LENGTH = struct.Struct("!I")

COMMANDS = (
    ("GET", "/api/v1/health", "system.health"),
    ("POST", "/api/v1/auth/login", "auth.login"),
    ("POST", "/api/v1/auth/logout", "auth.logout"),
    ("POST", "/api/v1/auth/change-password", "auth.change_password"),
    ("GET", "/api/v1/me", "me.get"),
    ("GET", "/api/v1/users", "users.list"),
    ("PATCH", "/api/v1/users/{user_id}/role", "users.role.update"),
    ("POST", "/api/v1/users/{user_id}/unlock", "users.unlock"),
    ("POST", "/api/v1/departments", "departments.create"),
    ("GET", "/api/v1/departments", "departments.list"),
    ("PUT", "/api/v1/departments/{department_id}", "departments.update"),
    ("DELETE", "/api/v1/departments/{department_id}", "departments.delete"),
    ("POST", "/api/v1/positions", "positions.create"),
    ("GET", "/api/v1/positions", "positions.list"),
    ("PUT", "/api/v1/positions/{position_id}", "positions.update"),
    ("DELETE", "/api/v1/positions/{position_id}", "positions.delete"),
    ("POST", "/api/v1/employees", "employees.create"),
    ("GET", "/api/v1/employees", "employees.list"),
    ("PUT", "/api/v1/employees/{employee_id}", "employees.update"),
    ("PATCH", "/api/v1/employees/{employee_id}/active", "employees.active.update"),
    ("POST", "/api/v1/shifts", "shifts.create"),
    ("GET", "/api/v1/shifts", "shifts.list"),
    ("PUT", "/api/v1/shifts/{shift_id}", "shifts.update"),
    ("DELETE", "/api/v1/shifts/{shift_id}", "shifts.delete"),
    ("POST", "/api/v1/shift-assignments", "shift_assignments.create"),
    ("GET", "/api/v1/shift-assignments", "shift_assignments.list"),
    ("POST", "/api/v1/devices", "devices.create"),
    ("PATCH", "/api/v1/devices/{device_id}/approve", "devices.approve"),
    ("GET", "/api/v1/devices", "devices.list"),
    ("DELETE", "/api/v1/devices/{device_id}", "devices.delete"),
    ("GET", "/api/v1/devices/me", "devices.me.list"),
    ("POST", "/api/v1/attendance/check-in", "attendance.check_in"),
    ("POST", "/api/v1/attendance/check-out", "attendance.check_out"),
    ("GET", "/api/v1/attendance", "attendance.list"),
    ("GET", "/api/v1/attendance/adjustments", "attendance.adjustments.list"),
    ("POST", "/api/v1/attendance/adjustments", "attendance.adjustments.create"),
    (
        "POST",
        "/api/v1/attendance/adjustments/{adjustment_id}/review",
        "attendance.adjustments.review",
    ),
    (
        "POST",
        "/api/v1/attendance/{attendance_id}/overtime/review",
        "attendance.overtime.review",
    ),
    ("POST", "/api/v1/leave-types", "leave_types.create"),
    ("GET", "/api/v1/leave-types", "leave_types.list"),
    ("PUT", "/api/v1/leave-types/{leave_type_id}", "leave_types.update"),
    ("DELETE", "/api/v1/leave-types/{leave_type_id}", "leave_types.delete"),
    ("PUT", "/api/v1/leave-balances", "leave_balances.update"),
    ("GET", "/api/v1/leave-balances", "leave_balances.list"),
    ("POST", "/api/v1/leaves", "leaves.create"),
    ("GET", "/api/v1/leaves", "leaves.list"),
    ("POST", "/api/v1/leaves/{leave_id}/cancel", "leaves.cancel"),
    ("POST", "/api/v1/leaves/{leave_id}/review", "leaves.review"),
    ("POST", "/api/v1/random-checks/{employee_id:int}", "random_checks.create"),
    ("POST", "/api/v1/random-checks/respond", "random_checks.respond"),
    ("GET", "/api/v1/random-checks", "random_checks.list"),
    ("GET", "/api/v1/security-alerts", "security_alerts.list"),
    ("POST", "/api/v1/security-alerts/{alert_id}/resolve", "security_alerts.resolve"),
    ("GET", "/api/v1/notifications", "notifications.list"),
    ("POST", "/api/v1/notifications/{notification_id}/read", "notifications.read"),
    ("GET", "/api/v1/payroll", "payroll.list"),
    ("GET", "/api/v1/me/payroll", "me.payroll.get"),
    ("PUT", "/api/v1/payroll/profiles/{employee_id}", "payroll.profiles.update"),
    ("GET", "/api/v1/reports/attendance", "reports.attendance.list"),
    ("GET", "/api/v1/reports/attendance.xlsx", "reports.attendance_xlsx"),
    ("GET", "/api/v1/reports/attendance.pdf", "reports.attendance_pdf"),
    ("GET", "/api/v1/dashboard", "dashboard.get"),
    ("GET", "/api/v1/settings", "settings.list"),
    ("DELETE", "/api/v1/admin/records/{resource}", "admin.records.delete"),
    ("PUT", "/api/v1/settings/{key}", "settings.update"),
    ("GET", "/api/v1/audit-logs", "audit_logs.list"),
    ("GET", "/api/v1/clients", "clients.list"),
    ("POST", "/api/v1/admin/backup", "admin.backup"),
    ("GET", "/api/v1/admin/backups", "admin.backups.list"),
    ("POST", "/api/v1/admin/restore/{filename}", "admin.restore"),
)


class ProtocolError(ValueError):
    pass


def resolve_command(method: str, path: str) -> tuple[str, dict[str, str]]:
    """Resolve the desktop client's local operation path to a socket command."""
    normalized_method = method.upper()
    if not isinstance(path, str) or not path.startswith("/") or len(path) > 2048:
        raise ProtocolError("Invalid command")
    path_segments = path.strip("/").split("/")
    for command_method, template, command in COMMANDS:
        if command_method != normalized_method:
            continue
        template_segments = template.strip("/").split("/")
        if len(path_segments) != len(template_segments):
            continue
        arguments = {}
        matched = True
        for expected, actual in zip(template_segments, path_segments, strict=True):
            parameter = re.fullmatch(r"\{([a-zA-Z_]\w*)(?::([a-zA-Z_]+))?\}", expected)
            if parameter:
                name, converter = parameter.groups()
                if converter == "int" and not actual.isdecimal():
                    matched = False
                    break
                arguments[name] = unquote(actual)
            elif unquote(expected) != unquote(actual):
                matched = False
                break
        if matched:
            return command, arguments
    raise ProtocolError("Unsupported socket command")


def encode_frame(header: dict[str, Any], payload: bytes = b"") -> bytes:
    if len(payload) > PAYLOAD_LIMIT:
        raise ProtocolError("Socket payload exceeds the configured limit")
    frame_header = dict(header)
    frame_header["payload_length"] = len(payload)
    encoded_header = json.dumps(
        frame_header, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    if not encoded_header or len(encoded_header) > HEADER_LIMIT:
        raise ProtocolError("Socket header exceeds the configured limit")
    return _LENGTH.pack(len(encoded_header)) + encoded_header + payload


def _decode_header(encoded: bytes) -> dict[str, Any]:
    try:
        header = json.loads(encoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("Invalid socket frame header") from exc
    if not isinstance(header, dict):
        raise ProtocolError("Socket frame header must be an object")
    payload_length = header.get("payload_length")
    if (
        isinstance(payload_length, bool)
        or not isinstance(payload_length, int)
        or payload_length < 0
        or payload_length > PAYLOAD_LIMIT
    ):
        raise ProtocolError("Invalid socket payload length")
    return header


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < length:
        chunk = sock.recv(length - len(chunks))
        if not chunk:
            raise EOFError("Socket closed before frame completed")
        chunks.extend(chunk)
    return bytes(chunks)


def recv_frame(sock: socket.socket) -> tuple[dict[str, Any], bytes]:
    header_length = _LENGTH.unpack(_recv_exact(sock, _LENGTH.size))[0]
    if not 0 < header_length <= HEADER_LIMIT:
        raise ProtocolError("Invalid socket header length")
    header = _decode_header(_recv_exact(sock, header_length))
    payload = _recv_exact(sock, header["payload_length"])
    return header, payload


def send_frame(sock: socket.socket, header: dict[str, Any], payload: bytes = b"") -> None:
    sock.sendall(encode_frame(header, payload))


async def read_frame(reader: asyncio.StreamReader) -> tuple[dict[str, Any], bytes]:
    try:
        header_length = _LENGTH.unpack(await reader.readexactly(_LENGTH.size))[0]
        if not 0 < header_length <= HEADER_LIMIT:
            raise ProtocolError("Invalid socket header length")
        header = _decode_header(await reader.readexactly(header_length))
        payload = await reader.readexactly(header["payload_length"])
    except asyncio.IncompleteReadError as exc:
        raise EOFError("Socket closed before frame completed") from exc
    return header, payload


async def write_frame(
    writer: asyncio.StreamWriter, header: dict[str, Any], payload: bytes = b""
) -> None:
    writer.write(encode_frame(header, payload))
    await writer.drain()
