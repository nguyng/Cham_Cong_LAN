import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC
from functools import partial

import jwt
from sqlalchemy.exc import SQLAlchemyError

from app.core.security import decode_token, hash_token
from app.database.session import SessionLocal
from app.models.entities import Device, LoginSession, User
from app.operations.common import now_utc
from app.services.connection_manager import manager
from app.services.file_transfer import inspect_file_payload
from app.services.runtime import background_services_lifespan
from app.services.server_monitor import ServerMonitor, server_monitor
from app.services.socket_dispatcher import dispatch_command
from socket_protocol import ProtocolError, read_frame, write_frame

logger = logging.getLogger("attendance.server")


class _SocketSubscriber:
    def __init__(self, writer: asyncio.StreamWriter, lock: asyncio.Lock):
        self.writer = writer
        self.lock = lock

    async def send_json(self, payload: dict):
        async with self.lock:
            await write_frame(self.writer, {"kind": "event", "message": payload})


async def _dispatch_command(
    message: dict,
    body: bytes,
    client_address: tuple[str, int],
) -> tuple[dict, bytes]:
    return await dispatch_command(message, body, client_address)


def _authenticate_subscription(token: object) -> tuple[int, str] | None:
    if not isinstance(token, str) or not token:
        return None
    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
        session_id = payload["sid"]
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        return None
    with SessionLocal() as db:
        session = db.query(LoginSession).filter_by(
            id=session_id,
            user_id=user_id,
            token_hash=hash_token(token),
            revoked_at=None,
        ).first()
        user = db.get(User, user_id)
        if (
            not session
            or not user
            or not user.active
            or session.expires_at.replace(tzinfo=UTC) <= now_utc()
        ):
            return None
    return user_id, token


def _client_details(token: object) -> tuple[str, str] | None:
    authenticated = _authenticate_subscription(token)
    if authenticated is None:
        return None
    with SessionLocal() as db:
        user = db.get(User, authenticated[0])
        if not user:
            return None
        session_id = decode_token(token)["sid"]
        session = db.get(LoginSession, session_id)
        machine = user.username
        if session and session.device_fingerprint and user.employee_id:
            device = db.query(Device).filter_by(
                employee_id=user.employee_id,
                fingerprint_hash=hash_token(session.device_fingerprint),
                active=True,
            ).first()
            if device:
                machine = device.device_name
        employee_name = user.employee.full_name if user.employee else ""
        return machine, employee_name


def _device_name(payload: bytes) -> str:
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    name = data.get("device_name") if isinstance(data, dict) else None
    return name.strip()[:120] if isinstance(name, str) else ""


async def _handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    monitor: ServerMonitor = server_monitor,
):
    peer = writer.get_extra_info("peername") or ("", 0)
    client_address = (str(peer[0]), int(peer[1]))
    connection_id = uuid.uuid4().hex
    write_lock = asyncio.Lock()
    subscriber = None
    subscriber_user_id = None
    machine = "Chưa xác định"
    employee = "Chưa xác thực"
    current_message = {}
    current_payload = b""
    packet_started = time.perf_counter()
    monitor.client_connected(connection_id, *client_address)
    try:
        while True:
            packet_started = time.perf_counter()
            current_message = {}
            current_payload = b""
            message, payload = await asyncio.wait_for(read_frame(reader), timeout=60)
            packet_started = time.perf_counter()
            current_message = message
            current_payload = payload
            kind = message.get("kind")
            if kind == "command":
                command = message.get("command", "unknown")
                monitor.update_client(
                    connection_id,
                    status=f"Đang xử lý: {command}",
                    command=str(command),
                )
                result, response_body = await _dispatch_command(
                    message, payload, client_address
                )
                result_code = result.get("result_code")
                credentials = message.get("credentials", {})
                token = credentials.get("token") if isinstance(credentials, dict) else None
                if not token and command == "auth.login" and result_code == 200:
                    try:
                        token = json.loads(response_body.decode("utf-8")).get("access_token")
                    except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
                        token = None
                if result_code is not None and result_code < 400 and token:
                    try:
                        details = await asyncio.to_thread(_client_details, token)
                    except SQLAlchemyError:
                        logger.exception("Could not read socket client identity")
                        details = None
                    if details:
                        employee = details[1] or "Chưa có hồ sơ nhân viên"
                        if machine == "Chưa xác định":
                            machine = details[0]
                detected_machine = _device_name(payload)
                if detected_machine:
                    machine = detected_machine
                monitor.update_client(
                    connection_id,
                    machine=machine,
                    employee=employee,
                    status=f"Đã xử lý ({result_code})",
                    command=str(command),
                )
                monitor.record_packet(
                    ip=client_address[0],
                    port=client_address[1],
                    machine=machine,
                    employee=employee,
                    packet_type="command",
                    command=str(command),
                    payload=payload,
                    duration_ms=(time.perf_counter() - packet_started) * 1000,
                    result_code=result_code if isinstance(result_code, int) else None,
                    response_body=response_body,
                )
                async with write_lock:
                    await write_frame(writer, result, response_body)
            elif kind == "file":
                credentials = message.get("credentials", {})
                token = credentials.get("token") if isinstance(credentials, dict) else None
                details = (
                    await asyncio.to_thread(_client_details, token)
                    if isinstance(token, str) and token
                    else None
                )
                if details is None:
                    result_code = 401
                    response = {"detail": "Cần đăng nhập để gửi tệp lên máy chủ."}
                else:
                    machine = details[0] or machine
                    employee = details[1] or "Chưa có hồ sơ nhân viên"
                    try:
                        response = await asyncio.to_thread(
                            inspect_file_payload,
                            message.get("filename"),
                            payload,
                        )
                        result_code = 200
                    except ValueError as exc:
                        result_code = 400
                        response = {"detail": str(exc)}
                response_body = json.dumps(
                    response, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
                monitor.update_client(
                    connection_id,
                    machine=machine,
                    employee=employee,
                    status=f"Đã xử lý tệp ({result_code})",
                    command="file.receive",
                )
                monitor.record_packet(
                    ip=client_address[0],
                    port=client_address[1],
                    machine=machine,
                    employee=employee,
                    packet_type="Tệp",
                    command="file.receive",
                    payload=payload,
                    duration_ms=(time.perf_counter() - packet_started) * 1000,
                    result_code=result_code,
                    response_body=response_body,
                )
                await write_frame(
                    writer,
                    {
                        "kind": "result",
                        "result_code": result_code,
                        "metadata": [
                            ("content-type", "application/json; charset=utf-8")
                        ],
                    },
                    response_body,
                )
            elif kind == "subscribe":
                if subscriber is not None:
                    raise ProtocolError("Only one subscription is allowed per connection")
                authenticated = _authenticate_subscription(message.get("token"))
                if authenticated is None:
                    monitor.record_packet(
                        ip=client_address[0],
                        port=client_address[1],
                        machine=machine,
                        employee=employee,
                        packet_type="Realtime",
                        command="realtime.subscribe",
                        payload=payload,
                        duration_ms=(time.perf_counter() - packet_started) * 1000,
                        result_code=401,
                        response_body=b"Khong xac thuc duoc phien realtime",
                    )
                    await write_frame(
                        writer, {"kind": "event", "message": {"type": "unauthorized"}}
                    )
                    return
                subscriber_user_id, _ = authenticated
                subscriber = _SocketSubscriber(writer, write_lock)
                await manager.connect(subscriber_user_id, subscriber, client_address[0])
                try:
                    identity = await asyncio.to_thread(_client_details, authenticated[1])
                except SQLAlchemyError:
                    logger.exception("Could not read realtime socket client identity")
                    identity = None
                identity = identity or ("", "")
                machine = identity[0] or machine
                employee = identity[1] or employee
                monitor.update_client(
                    connection_id,
                    machine=machine,
                    employee=employee,
                    status="Realtime đang kết nối",
                    command="realtime.subscribe",
                )
                monitor.record_packet(
                    ip=client_address[0],
                    port=client_address[1],
                    machine=machine,
                    employee=employee,
                    packet_type="Realtime",
                    command="realtime.subscribe",
                    payload=payload,
                    duration_ms=(time.perf_counter() - packet_started) * 1000,
                    result_code=200,
                    response_body="Kết nối realtime đã sẵn sàng".encode("utf-8"),
                )
                await subscriber.send_json(
                    {"type": "connected", "server_time": now_utc().isoformat()}
                )
            elif kind == "ping" and subscriber is not None:
                monitor.record_packet(
                    ip=client_address[0],
                    port=client_address[1],
                    machine=machine,
                    employee=employee,
                    packet_type="Realtime",
                    command="realtime.ping",
                    payload=payload,
                    duration_ms=(time.perf_counter() - packet_started) * 1000,
                    result_code=200,
                    response_body=b"Pong",
                )
                async with write_lock:
                    await write_frame(
                        writer, {"kind": "event", "message": {"type": "pong"}}
                    )
            else:
                raise ProtocolError("Unsupported socket packet")
    except (EOFError, TimeoutError):
        pass
    except (ConnectionError, OSError):
        logger.info("Client socket disconnected: %s", client_address)
    except (ProtocolError, UnicodeError) as exc:
        logger.warning("Invalid socket packet from %s: %s", client_address, exc)
        monitor.record_packet(
            ip=client_address[0],
            port=client_address[1],
            machine=machine,
            employee=employee,
            packet_type="Gói tin lỗi",
            command=str(current_message.get("command", current_message.get("kind", "invalid"))),
            payload=current_payload,
            duration_ms=(time.perf_counter() - packet_started) * 1000,
            result_code=400,
            response_body=str(exc).encode("utf-8", errors="replace"),
        )
        try:
            await write_frame(
                writer,
                {
                    "kind": "result",
                    "result_code": 400,
                    "metadata": [["content-type", "application/json; charset=utf-8"]],
                },
                json.dumps(
                    {"detail": "Gói tin gửi lên không hợp lệ."}, ensure_ascii=False
                ).encode("utf-8"),
            )
        except (ConnectionError, OSError):
            pass
    except SQLAlchemyError:
        logger.exception("Database operation failed for socket client %s", client_address)
        monitor.record_packet(
            ip=client_address[0],
            port=client_address[1],
            machine=machine,
            employee=employee,
            packet_type="Lỗi xử lý",
            command=str(current_message.get("command", "unknown")),
            payload=current_payload,
            duration_ms=(time.perf_counter() - packet_started) * 1000,
            result_code=500,
            response_body="Hệ thống đang gặp sự cố.".encode("utf-8"),
        )
        try:
            await write_frame(
                writer,
                {
                    "kind": "result",
                    "result_code": 500,
                    "metadata": [["content-type", "application/json; charset=utf-8"]],
                },
                json.dumps(
                    {"detail": "Hệ thống đang gặp sự cố. Vui lòng thử lại sau."},
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        except (ConnectionError, OSError):
            pass
    except Exception:
        logger.exception("Unexpected socket client failure for %s", client_address)
        try:
            monitor.record_packet(
                ip=client_address[0],
                port=client_address[1],
                machine=machine,
                employee=employee,
                packet_type="Lỗi xử lý",
                command=str(current_message.get("command", "unknown")),
                payload=current_payload,
                duration_ms=(time.perf_counter() - packet_started) * 1000,
                result_code=500,
                response_body="Hệ thống đang gặp sự cố.".encode("utf-8"),
            )
        except Exception:
            logger.exception(
                "Could not record unexpected socket client failure for %s",
                client_address,
            )
        try:
            await write_frame(
                writer,
                {
                    "kind": "result",
                    "result_code": 500,
                    "metadata": [["content-type", "application/json; charset=utf-8"]],
                },
                json.dumps(
                    {"detail": "Hệ thống đang gặp sự cố. Vui lòng thử lại sau."},
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        except (ConnectionError, OSError):
            logger.info("Could not return socket error to disconnected client %s", client_address)
    finally:
        if subscriber is not None and subscriber_user_id is not None:
            await manager.disconnect(subscriber_user_id, subscriber)
        monitor.client_disconnected(connection_id)
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


@asynccontextmanager
async def tcp_server(
    host: str,
    port: int,
    monitor: ServerMonitor = server_monitor,
):
    monitor.set_server_state("starting", host, port)
    monitor.record_system_event("server.starting", f"Đang mở socket {host}:{port}")
    server = None
    bound_port = port
    failed = False
    try:
        async with background_services_lifespan():
            server = await asyncio.start_server(
                partial(_handle_client, monitor=monitor),
                host,
                port,
                limit=1024 * 1024,
            )
            if server.sockets:
                bound_port = int(server.sockets[0].getsockname()[1])
            monitor.set_server_state("running", host, bound_port)
            monitor.record_system_event(
                "server.started", f"Đang lắng nghe TCP tại {host}:{bound_port}"
            )
            try:
                yield server
            finally:
                server.close()
                await server.wait_closed()
    except Exception as exc:
        failed = True
        monitor.set_server_state("error", host, bound_port, error=str(exc))
        monitor.record_system_event("server.error", str(exc))
        raise
    finally:
        if not failed and server is not None and not server.is_serving():
            monitor.set_server_state("stopped", host, bound_port)
            monitor.record_system_event("server.stopped", "Socket server đã dừng")


async def serve(host: str, port: int):
    async with tcp_server(host, port) as server:
        sockets = server.sockets or []
        for listening_socket in sockets:
            address = listening_socket.getsockname()
            logger.info("TCP socket listening on %s:%s", address[0], address[1])
        await server.serve_forever()
