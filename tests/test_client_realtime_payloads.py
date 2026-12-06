import os
import subprocess
import sys
from pathlib import Path


def test_malformed_realtime_payload_does_not_hide_next_message():
    root = Path(__file__).resolve().parents[1]
    script = r"""
import socket
import threading

from PySide6.QtCore import Qt
from app.network import realtime
from socket_protocol import recv_frame, send_frame

events = {"connections": [], "errors": [], "messages": []}
listener = socket.socket()
listener.bind(("127.0.0.1", 0))
listener.listen(1)
port = listener.getsockname()[1]

def serve():
    connection, _ = listener.accept()
    request, _ = recv_frame(connection)
    assert request["kind"] == "subscribe"
    send_frame(connection, {"kind": "event", "message": {"type": "connected"}})
    send_frame(connection, {"kind": "event", "message": "malformed"})
    send_frame(
        connection, {"kind": "event", "message": {"type": "attendance_changed"}}
    )
    connection.recv(1)
    connection.close()

server_thread = threading.Thread(target=serve, daemon=True)
server_thread.start()
thread = realtime.RealtimeThread(
    lambda: "127.0.0.1", lambda: port, lambda: "test-token"
)
thread.connection_changed.connect(events["connections"].append, Qt.DirectConnection)
thread.error.connect(events["errors"].append, Qt.DirectConnection)
thread.message.connect(events["messages"].append, Qt.DirectConnection)
thread.message.connect(lambda _message: setattr(thread, "running", False), Qt.DirectConnection)
thread.start()
assert thread.wait(2000)
server_thread.join(timeout=2)
listener.close()
assert events["connections"] == [True, False]
assert events["errors"] == []
assert events["messages"] == [{"type": "attendance_changed"}]
print("REALTIME_PAYLOAD_OK")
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
    assert "REALTIME_PAYLOAD_OK" in result.stdout
