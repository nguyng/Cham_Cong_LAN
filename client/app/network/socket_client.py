import ipaddress
import json
import socket
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from socket_protocol import (
    PAYLOAD_LIMIT,
    ProtocolError,
    recv_frame,
    resolve_command,
    send_frame,
)

from ..device_identity import machine_fingerprint
from ..files import write_text_atomic


class SocketError(RuntimeError):
    """User-facing server or network failure."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


RESPONSE_ERROR_MESSAGES = {
    "Tên đăng nhập hoặc mật khẩu không đúng": "Tên đăng nhập hoặc mật khẩu chưa đúng.",
    "Thiết bị chưa được quản trị viên phê duyệt": "Thiết bị chưa được duyệt. Hãy liên hệ quản lý.",
    "Chỉ được check-in trong giờ của ca làm đã phân": "Chỉ check-in trong giờ ca đã phân.",
    "Ca này đã được check-in": "Ca này đã được check-in rồi.",
    "Không có ca đang mở để check-out": "Bạn chưa có ca đang làm để check-out.",
    "Giờ check-out phải sau giờ check-in": "Giờ ra phải sau giờ vào.",
    "Không có ca làm phù hợp tại thời điểm hiện tại": "Hiện không có ca làm phù hợp.",
    "Server yêu cầu tọa độ GPS; chức năng dự phòng bằng IP nội bộ đang bị tắt": (
        "Không xác định được vị trí. Hãy bật quyền vị trí."
    ),
}

STATUS_ERROR_MESSAGES = {
    400: "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại.",
    401: "Phiên đăng nhập hết hạn. Vui lòng đăng nhập lại.",
    403: "Bạn không có quyền thực hiện thao tác này.",
    404: "Không tìm thấy dữ liệu.",
    409: "Không thể thực hiện lúc này. Vui lòng tải lại và thử lại.",
    410: "Yêu cầu đã hết hạn. Vui lòng thử lại.",
    422: "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại.",
    423: "Tài khoản đang tạm khóa.",
    429: "Bạn thao tác quá nhanh. Vui lòng thử lại sau.",
}


def _server_address(host: object, port: object) -> tuple[str, int]:
    if not isinstance(host, str) or not host.strip():
        raise SocketError("Thiếu địa chỉ máy chủ.")
    try:
        parsed_port = int(port)
        if not 1 <= parsed_port <= 65535:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise SocketError("Cổng máy chủ không hợp lệ.") from exc
    cleaned_host = host.strip()
    if any(character in cleaned_host for character in "/?#@"):
        raise SocketError("Địa chỉ máy chủ không hợp lệ.")
    return cleaned_host, parsed_port


def _legacy_address(value: str) -> tuple[str, int]:
    try:
        parsed = urlsplit(value.strip())
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise ValueError
        return _server_address(parsed.hostname, parsed.port or 8000)
    except (TypeError, ValueError) as exc:
        raise SocketError("Địa chỉ máy chủ không hợp lệ.") from exc


def _response_error(status: int, body: bytes) -> SocketError:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str) and detail in RESPONSE_ERROR_MESSAGES:
        message = RESPONSE_ERROR_MESSAGES[detail]
    elif isinstance(detail, str) and detail.startswith("Ngày trùng lịch:"):
        message = detail
    elif isinstance(detail, str) and detail == "Các ngày đã được phân ca này rồi":
        message = "Các ngày này đã được phân ca giống nhau rồi."
    elif (
        isinstance(detail, str)
        and status < 500
        and len(detail) <= 300
        and not any(
            marker in detail.lower()
            for marker in ("traceback", "internal server", "exception", "stacktrace")
        )
    ):
        message = detail
    elif status >= 500:
        message = "Hệ thống đang gặp sự cố. Vui lòng thử lại sau."
    else:
        message = STATUS_ERROR_MESSAGES.get(
            status, "Không thể hoàn tất thao tác. Vui lòng thử lại."
        )
    return SocketError(message, status)


class SocketClient:
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.config = self._load_config()
        self.token: str | None = None
        self.role: str | None = None
        self.employee_id: int | None = None
        self.is_root_admin = False
        self.device_registration_pending = False
        self._device_fingerprint = machine_fingerprint(config_path)

    @property
    def device_fingerprint(self) -> str:
        return self._device_fingerprint

    @property
    def server_address(self) -> str:
        host = self.config["server_host"]
        display_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
        return f"{display_host}:{self.config['server_port']}"

    def _load_config(self) -> dict:
        if not self.config_path.exists():
            example = self.config_path.with_name("config.example.json")
            if example.exists():
                try:
                    config = json.loads(example.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise SocketError("Không đọc được cấu hình ứng dụng.") from exc
            else:
                config = {
                    "server_host": "127.0.0.1",
                    "server_port": 8000,
                    "allow_lan_ip_location_fallback": True,
                    "discovery_port": 37020,
                    "request_timeout_seconds": 10,
                }
        else:
            try:
                config = json.loads(self.config_path.read_text(encoding="utf-8"))
            except OSError as exc:
                raise SocketError("Không đọc được cấu hình ứng dụng.") from exc
            except ValueError as exc:
                raise SocketError("Cấu hình ứng dụng không hợp lệ.") from exc
        if not isinstance(config, dict):
            raise SocketError("Thiếu địa chỉ máy chủ.")
        if "server_url" in config and (
            "server_host" not in config or "server_port" not in config
        ):
            config["server_host"], config["server_port"] = _legacy_address(
                config["server_url"]
            )
        host, port = _server_address(
            config.get("server_host"), config.get("server_port", 8000)
        )
        config["server_host"] = host
        config["server_port"] = port
        try:
            if int(config.get("discovery_port", 37020)) not in range(1, 65536):
                raise ValueError
            if float(config.get("request_timeout_seconds", 10)) <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise SocketError("Thiết lập kết nối không hợp lệ.") from exc
        if not isinstance(config.get("allow_lan_ip_location_fallback", True), bool):
            raise SocketError("Thiết lập kết nối không hợp lệ.")
        config.pop("server_url", None)
        config.pop("verify_tls", None)
        return config

    @property
    def local_server(self) -> bool:
        host = self.config["server_host"]
        local_names = {"localhost", socket.gethostname().lower(), socket.getfqdn().lower()}
        if host.lower() in local_names:
            return True
        try:
            target = ipaddress.ip_address(host.split("%", 1)[0].strip("[]"))
        except ValueError:
            try:
                addresses = {
                    ipaddress.ip_address(item[4][0].split("%", 1)[0])
                    for item in socket.getaddrinfo(host, None)
                }
            except (OSError, ValueError):
                return False
            return any(address.is_loopback for address in addresses)
        if target.is_loopback:
            return True
        try:
            local_addresses = {
                ipaddress.ip_address(item[4][0].split("%", 1)[0])
                for item in socket.getaddrinfo(socket.gethostname(), None)
            }
        except (OSError, ValueError):
            return False
        return target in local_addresses

    def _exchange(self, header: dict, payload: bytes = b"") -> tuple[dict, bytes]:
        timeout = float(self.config.get("request_timeout_seconds", 10))
        try:
            with socket.create_connection(
                (self.config["server_host"], self.config["server_port"]),
                timeout=timeout,
            ) as connection:
                connection.settimeout(timeout)
                send_frame(connection, header, payload)
                response_header, response_body = recv_frame(connection)
        except (socket.timeout, TimeoutError) as exc:
            raise SocketError("Máy chủ không phản hồi. Vui lòng thử lại.") from exc
        except (OSError, EOFError, ProtocolError) as exc:
            raise SocketError(
                "Không kết nối được máy chủ. Hãy kiểm tra mạng và thử lại."
            ) from exc
        return response_header, response_body

    def _perform(self, method: str, path: str, params=None, headers=None, body=b""):
        request_headers = dict(headers or {})
        try:
            command, path_arguments = resolve_command(method, path)
        except ProtocolError as exc:
            raise SocketError("Chức năng này chưa được hỗ trợ bởi máy chủ.") from exc
        token = self.token
        if token is None:
            authorization = next(
                (
                    value
                    for name, value in request_headers.items()
                    if name.lower() == "authorization"
                ),
                None,
            )
            if isinstance(authorization, str) and authorization.startswith("Bearer "):
                token = authorization[7:]
        query_arguments = {}
        for key, value in (params or {}).items():
            if value is None:
                continue
            if isinstance(value, (list, tuple)):
                query_arguments[key] = [self._query_value(item) for item in value]
            else:
                query_arguments[key] = self._query_value(value)
        try:
            response, response_body = self._exchange(
                {
                    "kind": "command",
                    "command": command,
                    "arguments": {
                        "path": path_arguments,
                        "query": query_arguments,
                    },
                    "credentials": {"token": token},
                },
                body,
            )
        except SocketError:
            raise
        result_code = response.get("result_code")
        if not isinstance(result_code, int):
            raise SocketError("Không đọc được dữ liệu từ máy chủ.")
        if result_code >= 400:
            raise _response_error(result_code, response_body)
        return result_code, response_body

    @staticmethod
    def _query_value(value):
        if isinstance(value, bool):
            return "true" if value else "false"
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return str(value)

    def request(self, method: str, path: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        params = kwargs.pop("params", None)
        json_body = kwargs.pop("json", None)
        content = kwargs.pop("content", None)
        if kwargs:
            raise TypeError(f"Unsupported socket request options: {', '.join(kwargs)}")
        try:
            if json_body is not None and content is not None:
                raise ValueError("JSON and binary content cannot be sent together")
            if json_body is not None:
                body = json.dumps(
                    json_body, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
                if not any(name.lower() == "content-type" for name in headers):
                    headers["Content-Type"] = "application/json"
            elif isinstance(content, str):
                body = content.encode("utf-8")
            elif isinstance(content, bytes):
                body = content
            elif content is None:
                body = b""
            else:
                raise TypeError("Socket content must be text or bytes")
            if body and not any(name.lower() == "content-type" for name in headers):
                headers["Content-Type"] = "application/octet-stream"
            result_code, response_body = self._perform(
                method, path, params=params, headers=headers, body=body
            )
        except (UnicodeEncodeError, TypeError, ValueError) as exc:
            raise SocketError("Dữ liệu gửi lên không hợp lệ.") from exc
        if result_code == 204:
            return None
        try:
            return json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SocketError("Không đọc được dữ liệu từ máy chủ.") from exc

    def send_file(self, file_path: Path) -> dict:
        if not self.token:
            raise SocketError("Vui lòng đăng nhập trước khi gửi tệp.")
        path = Path(file_path)
        if not path.is_file():
            raise SocketError("Không tìm thấy tệp cần gửi.")
        try:
            with path.open("rb") as source:
                payload = source.read(PAYLOAD_LIMIT + 1)
        except OSError as exc:
            raise SocketError("Không thể đọc tệp cần gửi.") from exc
        if len(payload) > PAYLOAD_LIMIT:
            raise SocketError("Tệp vượt quá giới hạn dung lượng cho phép.")
        response, response_body = self._exchange(
            {
                "kind": "file",
                "filename": path.name,
                "credentials": {"token": self.token},
            },
            payload,
        )
        result_code = response.get("result_code")
        if not isinstance(result_code, int):
            raise SocketError("Không đọc được dữ liệu từ máy chủ.")
        if result_code >= 400:
            raise _response_error(result_code, response_body)
        try:
            result = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SocketError("Không đọc được dữ liệu từ máy chủ.") from exc
        if not isinstance(result, dict):
            raise SocketError("Không đọc được dữ liệu từ máy chủ.")
        return result

    def clear_session(self):
        self.token = None
        self.role = None
        self.employee_id = None
        self.is_root_admin = False
        self.device_registration_pending = False

    def close(self):
        """Release client resources."""

    def login(self, username: str, password: str, register_device: bool = True):
        self.clear_session()
        data = self.request(
            "POST",
            "/api/v1/auth/login",
            json={
                "username": username,
                "password": password,
                "device_fingerprint": self.device_fingerprint if register_device else None,
            },
        )
        self.token = data["access_token"]
        self.role = data["role"]
        self.employee_id = data["employee_id"]
        self.is_root_admin = data.get("is_root_admin", False)
        if not register_device:
            return data
        try:
            registered = self.request(
                "POST",
                "/api/v1/devices",
                json={"fingerprint": self.device_fingerprint, "device_name": socket.gethostname()},
            )
            self.device_registration_pending = not registered["approved"]
        except SocketError:
            try:
                self.request("POST", "/api/v1/auth/logout")
            except SocketError:
                pass
            self.clear_session()
            raise
        return data

    def attendance(
        self,
        action: str,
        location: dict[str, float] | None = None,
        *,
        use_lan_ip_fallback: bool = False,
    ):
        payload = {
            "device_fingerprint": self.device_fingerprint,
            "idempotency_key": str(uuid.uuid4()),
        }
        if location:
            payload.update(location)
            payload["location_source"] = "GPS"
        elif use_lan_ip_fallback:
            payload["location_source"] = "LAN_IP_FALLBACK"
        return self.request("POST", f"/api/v1/attendance/{action}", json=payload)

    def download(self, path: str, params: dict | None = None) -> bytes:
        _, response_body = self._perform("GET", path, params=params)
        return response_body

    def discover(self, attempts: int = 3) -> str | None:
        port = int(self.config.get("discovery_port", 37020))
        for _ in range(attempts):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.settimeout(1.5)
                    sock.sendto(b"LAN_ATTENDANCE_DISCOVER_V1", ("255.255.255.255", port))
                    data, address = sock.recvfrom(512)
                    result = json.loads(data.decode("utf-8"))
                    if not isinstance(result, dict):
                        time.sleep(0.2)
                        continue
                    if (
                        result.get("service") != "LAN Attendance"
                        or result.get("protocol") != "tcp"
                        or result.get("version") != 1
                    ):
                        continue
                    return f"{address[0]}:{int(result['port'])}"
            except (TimeoutError, ValueError, KeyError, TypeError):
                time.sleep(0.2)
            except OSError as exc:
                raise SocketError("Không tìm được máy chủ trong mạng nội bộ.") from exc
        return None

    def set_server(self, address: str):
        if "://" in address:
            host, port = _legacy_address(address)
        else:
            raw = address.strip()
            if raw.startswith("["):
                closing = raw.find("]")
                if closing < 0 or raw[closing + 1 : closing + 2] != ":":
                    raise SocketError("Địa chỉ máy chủ không hợp lệ.")
                host, port = _server_address(raw[1:closing], raw[closing + 2 :])
            else:
                host, separator, raw_port = raw.rpartition(":")
                if not separator:
                    raise SocketError("Địa chỉ máy chủ không hợp lệ.")
                host, port = _server_address(host, raw_port)
        updated_config = {**self.config, "server_host": host, "server_port": port}
        try:
            write_text_atomic(
                self.config_path,
                json.dumps(updated_config, ensure_ascii=False, indent=2),
            )
        except OSError as exc:
            raise SocketError("Không lưu được địa chỉ máy chủ.") from exc
        self.config = updated_config
