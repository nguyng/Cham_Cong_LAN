import os
import subprocess
import sys
from pathlib import Path


def test_realtime_thread_stops_while_tcp_socket_is_waiting():
    root = Path(__file__).resolve().parents[1]
    script = r"""
import socket
import threading
from unittest.mock import patch

from app.network import realtime
from socket_protocol import recv_frame, send_frame

listener = socket.socket()
listener.bind(("127.0.0.1", 0))
listener.listen(1)
port = listener.getsockname()[1]
connected = threading.Event()

def serve():
    connection, _ = listener.accept()
    request, _ = recv_frame(connection)
    assert request["kind"] == "subscribe"
    send_frame(connection, {"kind": "event", "message": {"type": "connected"}})
    connected.set()
    connection.recv(1)
    connection.close()

server_thread = threading.Thread(target=serve, daemon=True)
server_thread.start()
thread = realtime.RealtimeThread(
    lambda: "127.0.0.1", lambda: port, lambda: "test-token"
)
thread.start()
assert connected.wait(timeout=2)
thread.stop()
assert thread.wait(2000)
server_thread.join(timeout=2)
listener.close()
assert not thread.isRunning()

errors = []
failing_thread = realtime.RealtimeThread(
    lambda: "127.0.0.1", lambda: 1, lambda: "test-token"
)
failing_thread.error.connect(errors.append)
failing_thread._stop_event.wait = lambda _delay: setattr(failing_thread, "running", False)
with patch(
    "app.network.realtime.socket.create_connection",
    side_effect=RuntimeError("unexpected socket failure"),
):
    failing_thread.run()
assert errors == ["Kết nối thông báo gặp lỗi. Hệ thống sẽ tự kết nối lại."]
print("REALTIME_STOP_OK")
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(root / "client")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert "REALTIME_STOP_OK" in result.stdout
