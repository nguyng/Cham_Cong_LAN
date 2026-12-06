"""Verify LAN socket connectivity and optionally an authenticated event subscription."""

import argparse
import getpass
import json
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from socket_protocol import ProtocolError, recv_frame, send_frame


def parse_address(value: str) -> tuple[str, int]:
    if value.startswith("["):
        closing = value.find("]")
        if closing < 0 or value[closing + 1 : closing + 2] != ":":
            raise ValueError("Địa chỉ IPv6 phải có dạng [địa_chỉ]:cổng")
        host, port = value[1:closing], value[closing + 2 :]
    else:
        host, separator, port = value.rpartition(":")
        if not separator:
            raise ValueError("Địa chỉ máy chủ phải có dạng IP:cổng")
    parsed_port = int(port)
    if (
        not host
        or any(character in host for character in "/?#@")
        or not 1 <= parsed_port <= 65535
    ):
        raise ValueError("Địa chỉ máy chủ hoặc cổng không hợp lệ")
    return host, parsed_port


def discover(port: int, timeout: float) -> dict:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as discovery_socket:
        discovery_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        discovery_socket.settimeout(timeout)
        discovery_socket.sendto(
            b"LAN_ATTENDANCE_DISCOVER_V1", ("255.255.255.255", port)
        )
        payload, address = discovery_socket.recvfrom(512)
    result = json.loads(payload.decode("utf-8"))
    if result.get("service") != "LAN Attendance" or (
        result.get("protocol") != "tcp" or result.get("version") != 1
    ):
        raise RuntimeError("Phản hồi UDP không đúng giao thức TCP LAN Attendance v1")
    result["address"] = address[0]
    return result


def socket_call(
    address: tuple[str, int],
    method: str,
    path: str,
    timeout: float,
    *,
    token: str | None = None,
    body: dict | None = None,
) -> tuple[dict, bytes]:
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = (
        json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if body is not None
        else b""
    )
    with socket.create_connection(address, timeout=timeout) as connection:
        connection.settimeout(timeout)
        send_frame(
            connection,
            {
                "kind": "call",
                "verb": method,
                "operation": path,
                "parameters": "",
                "metadata": headers,
            },
            payload,
        )
        response, response_body = recv_frame(connection)
    if response.get("kind") != "result":
        raise ProtocolError("Máy chủ trả gói tin không hợp lệ")
    if response.get("result_code", 500) >= 400:
        try:
            detail = json.loads(response_body.decode("utf-8")).get("detail")
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            detail = "Server từ chối thao tác"
        raise RuntimeError(str(detail))
    return response, response_body


def socket_round_trip(
    address: tuple[str, int], token: str, timeout: float
) -> dict:
    with socket.create_connection(address, timeout=timeout) as connection:
        connection.settimeout(timeout)
        send_frame(connection, {"kind": "subscribe", "token": token})
        response, _ = recv_frame(connection)
        connected = response.get("message")
        if response.get("kind") != "event" or not isinstance(connected, dict):
            raise RuntimeError("Socket không gửi gói tin xác nhận kết nối")
        if connected.get("type") != "connected":
            raise RuntimeError("Phiên realtime không được xác thực")
        send_frame(connection, {"kind": "ping"})
        pong, _ = recv_frame(connection)
        if pong.get("message", {}).get("type") != "pong":
            raise RuntimeError("Socket không phản hồi gói tin ping")
    return connected


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Nghiệm thu kết nối TCP LAN Attendance từ máy Client"
    )
    parser.add_argument("--server-address", required=True, help="Ví dụ 192.168.1.10:8000")
    parser.add_argument("--discovery-port", type=int, default=37020)
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--skip-discovery", action="store_true")
    parser.add_argument("--username", help="Nếu có, kiểm tra đăng nhập và realtime socket")
    arguments = parser.parse_args()

    checks: dict[str, object] = {}
    token = None
    try:
        address = parse_address(arguments.server_address)
        _, health_body = socket_call(address, "GET", "/api/v1/health", arguments.timeout)
        health = json.loads(health_body.decode("utf-8"))
        if health.get("status") != "ok":
            raise RuntimeError("Gói tin kiểm tra trạng thái không trả kết quả ok")
        checks["health"] = health

        if not arguments.skip_discovery:
            discovery = discover(arguments.discovery_port, arguments.timeout)
            if int(discovery["port"]) != address[1]:
                raise RuntimeError("Cổng discovery khác cổng TCP đã cấu hình")
            checks["discovery"] = discovery

        if arguments.username:
            password = getpass.getpass("Mật khẩu (không hiển thị): ")
            _, login_body = socket_call(
                address,
                "POST",
                "/api/v1/auth/login",
                arguments.timeout,
                body={"username": arguments.username, "password": password},
            )
            token = json.loads(login_body.decode("utf-8"))["access_token"]
            checks["socket_subscription"] = socket_round_trip(
                address, token, arguments.timeout
            )
            socket_call(
                address,
                "POST",
                "/api/v1/auth/logout",
                arguments.timeout,
                token=token,
            )
            token = None
            checks["authenticated_logout"] = True
    except (
        OSError,
        TimeoutError,
        ValueError,
        KeyError,
        RuntimeError,
        ProtocolError,
    ) as exc:
        print(
            json.dumps(
                {"ok": False, "error": str(exc), "checks": checks},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    print(json.dumps({"ok": True, "checks": checks}, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
