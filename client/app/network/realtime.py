import logging
import select
import socket
import time
from threading import Event

from PySide6.QtCore import QThread, Signal

from socket_protocol import ProtocolError, recv_frame, send_frame

logger = logging.getLogger(__name__)


class RealtimeThread(QThread):
    message = Signal(dict)
    connection_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, host_factory, port_factory, token_factory, parent=None):
        super().__init__(parent)
        self.host_factory = host_factory
        self.port_factory = port_factory
        self.token_factory = token_factory
        self.running = True
        self._socket: socket.socket | None = None
        self._stop_event = Event()

    def run(self):
        delay = 1
        while self.running:
            connection = None
            try:
                connection = socket.create_connection(
                    (self.host_factory(), self.port_factory()), timeout=10
                )
                connection.setblocking(True)
                self._socket = connection
                send_frame(
                    connection,
                    {"kind": "subscribe", "token": self.token_factory()},
                )
                if not select.select([connection], [], [], 10)[0]:
                    raise TimeoutError("Realtime subscription timed out")
                response, _ = recv_frame(connection)
                message = response.get("message")
                if response.get("kind") != "event" or not isinstance(message, dict):
                    raise ProtocolError("Invalid realtime subscription response")
                if message.get("type") == "unauthorized":
                    raise PermissionError("Realtime session is no longer valid")
                self.connection_changed.emit(True)
                delay = 1
                last_ping = time.monotonic()
                while self.running:
                    readable, _, _ = select.select([connection], [], [], 1)
                    if not readable:
                        if time.monotonic() - last_ping >= 20:
                            send_frame(connection, {"kind": "ping"})
                            last_ping = time.monotonic()
                        continue
                    event, _ = recv_frame(connection)
                    payload = event.get("message")
                    if event.get("kind") == "event" and isinstance(payload, dict):
                        self.message.emit(payload)
                        if payload.get("type") == "pong":
                            last_ping = time.monotonic()
            except (OSError, EOFError, ProtocolError, TimeoutError, PermissionError):
                if self.running:
                    logger.exception("Realtime TCP socket connection interrupted")
                    self.connection_changed.emit(False)
                    self.error.emit(
                        "Kết nối thông báo đang gián đoạn. Hệ thống sẽ tự kết nối lại."
                    )
                    self._stop_event.wait(delay)
                    delay = min(delay * 2, 30)
            except Exception:
                if self.running:
                    logger.exception("Unexpected realtime TCP client failure")
                    self.connection_changed.emit(False)
                    self.error.emit(
                        "Kết nối thông báo gặp lỗi. Hệ thống sẽ tự kết nối lại."
                    )
                    self._stop_event.wait(delay)
                    delay = min(delay * 2, 30)
            finally:
                self._socket = None
                if connection is not None:
                    try:
                        connection.close()
                    except OSError:
                        logger.warning("Unable to close realtime socket cleanly", exc_info=True)
        self.connection_changed.emit(False)

    def stop(self):
        self.running = False
        self.requestInterruption()
        self._stop_event.set()
        connection = self._socket
        if connection is not None:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                connection.close()
            except OSError:
                logger.warning("Unable to stop realtime socket cleanly", exc_info=True)
