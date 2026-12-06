import json
from pathlib import Path

import pytest

from client.app.network.socket_client import SocketClient, SocketError


@pytest.fixture
def runtime_path(request):
    directory = Path(".test-runtime") / "client-errors"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{request.node.name}.json"
    path.unlink(missing_ok=True)
    yield path
    path.unlink(missing_ok=True)


def api_with_exchange(config_path, exchange):
    api = SocketClient(config_path)
    api._exchange = exchange
    return api


def test_validation_response_hides_field_names_and_system_details(runtime_path):
    body = json.dumps(
        {
            "detail": [
                {
                    "loc": ["body", "employee_code"],
                    "msg": "Field required",
                    "type": "missing",
                }
            ]
        }
    ).encode()
    api = api_with_exchange(
        runtime_path,
        lambda *_args, **_kwargs: ({"result_code": 422}, body),
    )
    with pytest.raises(SocketError) as raised:
        api.request("POST", "/api/v1/employees", json={})

    assert raised.value.status_code == 422
    assert str(raised.value) == "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại."
    assert "employee_code" not in str(raised.value)
    assert "422" not in str(raised.value)


def test_internal_server_error_hides_codes_and_english_details(runtime_path):
    api = api_with_exchange(
        runtime_path,
        lambda *_args, **_kwargs: (
            {"result_code": 500},
            b'{"detail":"Internal Server Error. M\xc3\xa3 l\xe1\xbb\x97i: ABC123"}',
        ),
    )
    with pytest.raises(SocketError) as raised:
        api.request("GET", "/api/v1/dashboard")

    assert str(raised.value) == "Hệ thống đang gặp sự cố. Vui lòng thử lại sau."
    assert "ABC123" not in str(raised.value)
    assert "500" not in str(raised.value)
    assert "Internal Server Error" not in str(raised.value)


def test_attendance_conflict_uses_a_short_vietnamese_message(runtime_path):
    api = api_with_exchange(
        runtime_path,
        lambda *_args, **_kwargs: (
            {"result_code": 409},
            '{"detail":"Chỉ được check-in trong giờ của ca làm đã phân"}'.encode(),
        ),
    )
    with pytest.raises(SocketError) as raised:
        api.request("POST", "/api/v1/attendance/check-in")

    assert str(raised.value) == "Chỉ check-in trong giờ ca đã phân."
    assert "409" not in str(raised.value)


def test_invalid_success_response_and_timeout_are_user_friendly(runtime_path):
    api = api_with_exchange(
        runtime_path, lambda *_args, **_kwargs: ({"result_code": 200}, b"not-json")
    )
    with pytest.raises(SocketError, match="Không đọc được dữ liệu"):
        api.request("GET", "/api/v1/dashboard")

    def timeout(*_args, **_kwargs):
        raise SocketError("Máy chủ không phản hồi. Vui lòng thử lại.")

    api._exchange = timeout
    with pytest.raises(SocketError, match="Máy chủ không phản hồi"):
        api.request("GET", "/api/v1/dashboard")


def test_invalid_config_has_clear_startup_error(runtime_path):
    runtime_path.write_text("{invalid", encoding="utf-8")

    with pytest.raises(SocketError, match="Cấu hình ứng dụng không hợp lệ"):
        SocketClient(runtime_path)

    runtime_path.write_text(json.dumps({}), encoding="utf-8")
    with pytest.raises(SocketError, match="Thiếu địa chỉ máy chủ"):
        SocketClient(runtime_path)

    runtime_path.write_text(json.dumps({"server_url": "http://"}), encoding="utf-8")
    with pytest.raises(SocketError, match="Địa chỉ máy chủ không hợp lệ"):
        SocketClient(runtime_path)

    runtime_path.write_text(
        json.dumps({"server_host": "127.0.0.1", "server_port": "not-a-port"}),
        encoding="utf-8",
    )
    with pytest.raises(SocketError, match="Cổng máy chủ không hợp lệ"):
        SocketClient(runtime_path)


def test_attendance_sends_gps_coordinates(runtime_path):
    captured = {}

    def exchange(header, payload=b""):
        captured.update(json.loads(payload))
        captured["packet"] = header
        return {"result_code": 201}, b'{"status":"OPEN"}'

    api = api_with_exchange(runtime_path, exchange)
    api.attendance(
        "check-in",
        {
            "latitude": 10.776889,
            "longitude": 106.700806,
            "location_accuracy_meters": 8.5,
        },
    )

    assert captured["latitude"] == 10.776889
    assert captured["longitude"] == 106.700806
    assert captured["location_accuracy_meters"] == 8.5
    assert captured["device_fingerprint"]
    assert captured["idempotency_key"]
    assert captured["packet"]["kind"] == "command"
    assert captured["packet"]["command"] == "attendance.check_in"
    assert "verb" not in captured["packet"]
    assert "operation" not in captured["packet"]


def test_attendance_sends_explicit_lan_ip_fallback(runtime_path):
    captured = {}

    def exchange(_header, payload=b""):
        captured.update(json.loads(payload))
        return {"result_code": 201}, b'{"status":"OPEN"}'

    api = api_with_exchange(runtime_path, exchange)
    api.attendance("check-in", use_lan_ip_fallback=True)

    assert captured["location_source"] == "LAN_IP_FALLBACK"
    assert "latitude" not in captured
    assert "longitude" not in captured


def test_request_sends_binary_payload_unchanged(runtime_path):
    captured = {}
    file_payload = b"\x00\xffattendance attachment"

    def exchange(header, payload=b""):
        captured["packet"] = header
        captured["payload"] = payload
        return {"result_code": 200}, b'{"accepted":true}'

    api = api_with_exchange(runtime_path, exchange)
    assert api.request(
        "POST",
        "/api/v1/admin/backup",
        content=file_payload,
        headers={"Content-Type": "application/octet-stream"},
    ) == {"accepted": True}
    assert captured["payload"] == file_payload
    assert captured["packet"]["command"] == "admin.backup"


def test_server_validation_error_contains_field_details(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "", "password": ""},
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["detail"].startswith("Dữ liệu không hợp lệ:")
    assert payload["errors"]


def test_request_does_not_mutate_caller_headers(runtime_path):
    def exchange(header, _payload=b""):
        assert header["credentials"]["token"] == "session-token"
        assert header["kind"] == "command"
        assert "metadata" not in header
        return {"result_code": 200}, b'{"ok":true}'

    api = api_with_exchange(runtime_path, exchange)
    api.token = "session-token"
    headers = {"X-Request-Source": "test"}

    assert api.request("GET", "/api/v1/health", headers=headers) == {"ok": True}
    assert headers == {"X-Request-Source": "test"}


def test_realtime_socket_uses_the_configured_endpoint_without_exposing_token(runtime_path):
    api = SocketClient(runtime_path)
    api.token = "private-session-token"

    assert api.server_address == "127.0.0.1:8000"
    assert api.token not in api.server_address


def test_send_file_uses_a_binary_tcp_packet(runtime_path, tmp_path):
    source = tmp_path / "attendance.bin"
    payload = b"\x00attendance file\xff"
    source.write_bytes(payload)
    captured = {}

    def exchange(header, body):
        captured["header"] = header
        captured["body"] = body
        return {"result_code": 200}, b'{"filename":"attendance.bin"}'

    api = api_with_exchange(runtime_path, exchange)
    api.token = "session-token"

    assert api.send_file(source) == {"filename": "attendance.bin"}
    assert captured["header"] == {
        "kind": "file",
        "filename": "attendance.bin",
        "credentials": {"token": "session-token"},
    }
    assert captured["body"] == payload


def test_send_file_requires_login(runtime_path, tmp_path):
    source = tmp_path / "attendance.bin"
    source.write_bytes(b"file")
    api = SocketClient(runtime_path)

    with pytest.raises(SocketError, match="đăng nhập"):
        api.send_file(source)


def test_only_loopback_server_enables_coupled_shutdown(runtime_path):
    api = SocketClient(runtime_path)
    assert api.local_server is True

    api.config["server_host"] = "203.0.113.20"
    assert api.local_server is False
