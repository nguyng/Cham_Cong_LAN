import json
import logging
import socket
import threading

from app.core.config import get_settings

logger = logging.getLogger("attendance.server")


class DiscoveryServer:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="udp-discovery")
        self._thread.start()

    def stop(self):
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2)
        self._thread = None

    def _run(self):
        settings = get_settings()
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("0.0.0.0", settings.discovery_port))
                sock.settimeout(1)
                while not self._stop.is_set():
                    try:
                        data, address = sock.recvfrom(512)
                        if data == b"LAN_ATTENDANCE_DISCOVER_V1":
                            payload = json.dumps(
                                {
                                    "service": "LAN Attendance",
                                    "port": settings.server_port,
                                    "protocol": "tcp",
                                    "version": 1,
                                }
                            ).encode("utf-8")
                            sock.sendto(payload, address)
                    except TimeoutError:
                        continue
                    except OSError:
                        break
        except OSError:
            logger.warning(
                "Không thể mở cổng tìm kiếm máy chủ trên cổng %s.",
                settings.discovery_port,
            )


discovery_server = DiscoveryServer()
