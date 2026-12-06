import json

from app.services.server_monitor import ServerMonitor


def test_packet_logs_redact_credentials_and_track_connected_clients():
    monitor = ServerMonitor()
    monitor.client_connected("connection-1", "192.168.1.20", 51234)
    monitor.update_client(
        "connection-1",
        machine="Máy thu ngân",
        employee="Nhân viên A",
        status="Đang xử lý",
        command="attendance.check_in",
    )
    monitor.record_packet(
        ip="192.168.1.20",
        port=51234,
        machine="Máy thu ngân",
        employee="Nhân viên A",
        packet_type="command",
        command="auth.login",
        payload=json.dumps(
            {
                "username": "employee",
                "password": "do-not-log-this",
                "device_fingerprint": "private-device-id",
            }
        ).encode(),
        duration_ms=12.5,
        result_code=200,
        response_body=b'{"access_token":"private-jwt"}',
    )

    clients = monitor.clients_snapshot()
    logs = monitor.logs_snapshot()
    assert clients[0]["ip"] == "192.168.1.20"
    assert clients[0]["machine"] == "Máy thu ngân"
    assert clients[0]["employee"] == "Nhân viên A"
    assert logs[-1]["duration_ms"] == 12.5
    assert logs[-1]["client_ip"] == "192.168.1.20"
    assert logs[-1]["client_port"] == 51234
    assert "do-not-log-this" not in logs[-1]["received"]
    assert "private-device-id" not in logs[-1]["received"]
    assert "private-jwt" not in logs[-1]["response"]
    assert "[ĐÃ ẨN]" in logs[-1]["received"]

    monitor.client_disconnected("connection-1")
    assert monitor.clients_snapshot() == []
    assert monitor.logs_snapshot()[-1]["command"] == "socket.disconnect"
