import asyncio
import ipaddress
import logging
import socket
import threading

from app.services.server_monitor import ServerMonitor, server_monitor
from app.services.socket_server import tcp_server

logger = logging.getLogger("attendance.server.ui")


def format_socket_address(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def lan_addresses(host: str, port: int) -> list[str]:
    if host not in {"0.0.0.0", "::", ""}:
        try:
            results = socket.getaddrinfo(host, None, socket.AF_UNSPEC)
        except OSError:
            results = []
        resolved = {
            result[4][0].split("%", 1)[0]
            for result in results
            if result[4][0]
        }
        return [
            format_socket_address(address, port)
            for address in sorted(resolved or {host})
        ]
    addresses = set()
    try:
        results = socket.getaddrinfo(socket.gethostname(), None, socket.AF_UNSPEC)
    except OSError:
        results = []
    for result in results:
        raw_address = result[4][0].split("%", 1)[0]
        try:
            address = ipaddress.ip_address(raw_address)
        except ValueError:
            continue
        if host == "0.0.0.0" and address.version != 4:
            continue
        if host == "::" and address.version != 6:
            continue
        if address.is_loopback or address.is_link_local or address.is_unspecified:
            continue
        addresses.add(str(address))
    return [format_socket_address(address, port) for address in sorted(addresses)]


class ServerController:
    def __init__(self, host: str, port: int, monitor: ServerMonitor = server_monitor):
        self.host = host
        self.port = port
        self.monitor = monitor
        self._stop_requested = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_requested.clear()
        self.monitor.set_server_state(
            "starting",
            self.host,
            self.port,
            lan_addresses(self.host, self.port),
        )
        self._thread = threading.Thread(
            target=self._serve,
            name="attendance-tcp-server",
            daemon=True,
        )
        self._thread.start()

    def stop(self):
        if not self._thread or not self._thread.is_alive():
            return
        state = self.monitor.server_snapshot()
        bind_host = state["bind_host"] or self.host
        port = state["port"] or self.port
        addresses = state["addresses"] or lan_addresses(bind_host, port)
        self.monitor.set_server_state("stopping", bind_host, port, addresses)
        self.monitor.record_system_event("server.stopping", "Đang đóng TCP socket")
        self._stop_requested.set()

    def wait(self, timeout: float = 5):
        if self._thread:
            self._thread.join(timeout)

    def _serve(self):
        try:
            asyncio.run(self._run())
        except Exception as exc:
            logger.exception("Could not start or keep the TCP server running")
            self.monitor.set_server_state(
                "error",
                self.host,
                self.port,
                lan_addresses(self.host, self.port),
                str(exc),
            )

    async def _run(self):
        async with tcp_server(self.host, self.port, monitor=self.monitor):
            state = self.monitor.server_snapshot()
            bound_port = state["port"]
            self.monitor.set_server_state(
                "running",
                self.host,
                bound_port,
                lan_addresses(self.host, bound_port),
            )
            await asyncio.to_thread(self._stop_requested.wait)
