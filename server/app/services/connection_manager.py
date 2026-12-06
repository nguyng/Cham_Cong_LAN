import asyncio
import logging
from collections import defaultdict

logger = logging.getLogger("attendance.server")


class ConnectionManager:
    def __init__(self):
        self._connections: dict[int, set[object]] = defaultdict(set)
        self._connection_ips: dict[object, str] = {}
        self._lock = asyncio.Lock()

    async def connect(self, user_id: int, connection: object, client_ip: str):
        async with self._lock:
            self._connections[user_id].add(connection)
            self._connection_ips[connection] = client_ip

    async def disconnect(self, user_id: int, connection: object):
        async with self._lock:
            self._connections[user_id].discard(connection)
            self._connection_ips.pop(connection, None)
            if not self._connections[user_id]:
                self._connections.pop(user_id, None)

    async def send_user(self, user_id: int, payload: dict):
        dead: list[object] = []
        for connection in tuple(self._connections.get(user_id, ())):
            try:
                await connection.send_json(payload)
            except Exception:
                logger.exception(
                    "Could not deliver realtime event to user %s; disconnecting client",
                    user_id,
                )
                dead.append(connection)
        for connection in dead:
            try:
                await self.disconnect(user_id, connection)
            except Exception:
                logger.exception(
                    "Could not remove failed realtime connection for user %s",
                    user_id,
                )

    async def broadcast(self, payload: dict):
        for user_id in tuple(self._connections):
            try:
                await self.send_user(user_id, payload)
            except Exception:
                logger.exception(
                    "Could not broadcast realtime event to user %s",
                    user_id,
                )

    def connected_user_ids(self) -> list[int]:
        return sorted(self._connections)

    def connection_counts(self) -> dict[int, int]:
        return {
            user_id: len(connections)
            for user_id, connections in sorted(self._connections.items())
            if connections
        }

    def connection_ips(self) -> dict[int, list[str]]:
        return {
            user_id: sorted(
                {
                    self._connection_ips[connection]
                    for connection in connections
                    if connection in self._connection_ips
                }
            )
            for user_id, connections in sorted(self._connections.items())
            if connections
        }


manager = ConnectionManager()
