import json
import re
import threading
from collections import deque
from datetime import datetime

LOG_LIMIT = 5000
_SENSITIVE_KEYS = {
    "access_token",
    "authorization",
    "device_fingerprint",
    "fingerprint",
    "password",
    "current_password",
    "new_password",
    "token",
    "secret",
}
_SENSITIVE_TEXT = re.compile(
    r"(?i)\b(password|token|secret|authorization|device_fingerprint|fingerprint)"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_PREVIEW_LIMIT = 64 * 1024


def _redact_text(text: str) -> str:
    return _SENSITIVE_TEXT.sub(r"\1\2[ĐÃ ẨN]", text)


def _safe_value(value, key: str = ""):
    key = key.lower()
    if key in _SENSITIVE_KEYS or any(
        marker in key
        for marker in ("password", "token", "secret", "authorization", "fingerprint", "credential")
    ):
        return "[ĐÃ ẨN]"
    if isinstance(value, dict):
        return {str(name): _safe_value(item, str(name)) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value]
    return value


def _payload_summary(payload: bytes) -> tuple[str, str]:
    if not payload:
        return "—", "Không có payload"
    if len(payload) > _PREVIEW_LIMIT:
        packet_type = "JSON" if payload[:1024].lstrip().startswith((b"{", b"[")) else "Tệp nhị phân"
        return packet_type, f"Payload lớn ({len(payload):,} byte); đã ẩn nội dung xem trước"
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return "Tệp nhị phân", f"Dữ liệu nhị phân ({len(payload):,} byte)"
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        if any(not character.isprintable() and character not in "\r\n\t" for character in text):
            return "Tệp nhị phân", f"Dữ liệu nhị phân ({len(payload):,} byte)"
        return "Chuỗi văn bản", _redact_text(text.strip())[:1000]
    return "JSON", json.dumps(
        _safe_value(value),
        ensure_ascii=False,
        separators=(",", ":"),
    )[:1000]


def _result_summary(result_code: int | None, body: bytes) -> str:
    if result_code is None:
        return "Không có phản hồi"
    if not body:
        return "Không có nội dung phản hồi"
    if len(body) > _PREVIEW_LIMIT:
        file_type = "Excel" if body.startswith(b"PK") else "PDF" if body.startswith(b"%PDF") else "nhị phân"
        return f"Tệp {file_type} ({len(body):,} byte)"
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return f"Payload nhị phân ({len(body):,} byte)"
    if isinstance(value, dict) and isinstance(value.get("detail"), str):
        return _redact_text(value["detail"])[:500]
    return json.dumps(_safe_value(value), ensure_ascii=False, separators=(",", ":"))[:1000]


class ServerMonitor:
    def __init__(self):
        self._lock = threading.RLock()
        self._status = "stopped"
        self._bind_host = ""
        self._port = 0
        self._addresses: list[str] = []
        self._error = ""
        self._clients: dict[str, dict] = {}
        self._logs = deque(maxlen=LOG_LIMIT)
        self._sequence = 0

    def set_server_state(
        self,
        status: str,
        bind_host: str = "",
        port: int = 0,
        addresses: list[str] | None = None,
        error: str = "",
    ):
        with self._lock:
            self._status = status
            self._bind_host = bind_host
            self._port = port
            if addresses is not None:
                self._addresses = list(addresses)
            self._error = error

    def server_snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self._status,
                "bind_host": self._bind_host,
                "port": self._port,
                "addresses": list(self._addresses),
                "error": self._error,
            }

    def client_connected(self, connection_id: str, ip: str, port: int):
        with self._lock:
            self._clients[connection_id] = {
                "connection_id": connection_id,
                "ip": ip,
                "port": port,
                "machine": "Chưa xác định",
                "employee": "Chưa xác thực",
                "status": "Đã kết nối TCP",
                "connected_at": self._timestamp(),
                "last_command": "—",
            }
            self._append_log(
                ip=ip,
                port=port,
                machine="Chưa xác định",
                employee="Chưa xác thực",
                packet_type="Kết nối",
                command="socket.connect",
                received="Client mở kết nối TCP",
                duration_ms=None,
                result_code=0,
                response="Đã chấp nhận kết nối",
            )

    def record_system_event(self, command: str, result: str, result_code: int = 0):
        with self._lock:
            self._append_log(
                ip="SERVER",
                port=0,
                machine="Attendance Server",
                employee="—",
                packet_type="Trạng thái server",
                command=command,
                received="—",
                duration_ms=None,
                result_code=result_code,
                response=result,
            )

    def update_client(
        self,
        connection_id: str,
        *,
        machine: str | None = None,
        employee: str | None = None,
        status: str | None = None,
        command: str | None = None,
    ):
        with self._lock:
            client = self._clients.get(connection_id)
            if client is None:
                return
            if machine:
                client["machine"] = machine[:120]
            if employee:
                client["employee"] = employee[:120]
            if status:
                client["status"] = status[:120]
            if command:
                client["last_command"] = command[:120]

    def client_disconnected(self, connection_id: str, reason: str = "Client đã ngắt kết nối"):
        with self._lock:
            client = self._clients.pop(connection_id, None)
            if client is None:
                return
            self._append_log(
                ip=client["ip"],
                port=client["port"],
                machine=client["machine"],
                employee=client["employee"],
                packet_type="Ngắt kết nối",
                command="socket.disconnect",
                received="—",
                duration_ms=None,
                result_code=0,
                response=reason,
            )

    def clients_snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(client) for client in self._clients.values()]

    def record_packet(
        self,
        *,
        ip: str,
        port: int,
        machine: str,
        employee: str,
        packet_type: str,
        command: str,
        payload: bytes,
        duration_ms: float | None,
        result_code: int | None,
        response_body: bytes = b"",
    ):
        if packet_type == "Tệp":
            payload_type = "Tệp"
            payload_text = f"Dữ liệu tệp ({len(payload):,} byte); không ghi nội dung"
        else:
            payload_type, payload_text = _payload_summary(payload)
        if packet_type == "command":
            packet_type = payload_type
        with self._lock:
            self._append_log(
                ip=ip,
                port=port,
                machine=machine,
                employee=employee,
                packet_type=packet_type,
                command=command,
                received=payload_text,
                duration_ms=duration_ms,
                result_code=result_code,
                response=_result_summary(result_code, response_body),
            )

    def logs_after(self, sequence: int = 0) -> list[dict]:
        with self._lock:
            return [dict(entry) for entry in self._logs if entry["sequence"] > sequence]

    def logs_snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(entry) for entry in self._logs]

    def _append_log(self, **fields):
        self._sequence += 1
        ip = fields.pop("ip")
        port = fields.pop("port")
        self._logs.append(
            {
                "sequence": self._sequence,
                "timestamp": self._timestamp(),
                "client": f"{ip}:{port}",
                "client_ip": ip,
                "client_port": port,
                **fields,
            }
        )

    @staticmethod
    def _timestamp() -> str:
        return datetime.now().astimezone().isoformat(timespec="milliseconds")


server_monitor = ServerMonitor()
