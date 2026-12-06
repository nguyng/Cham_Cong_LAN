import asyncio
import hashlib
import json
import re
import socket
from types import SimpleNamespace

from app.core.security import decode_token
from app.services.connection_manager import manager
from app.services.server_monitor import server_monitor
from app.services.socket_server import tcp_server

from socket_protocol import COMMANDS, read_frame, resolve_command, write_frame


def test_tcp_socket_processes_login_business_command_and_binary_file():
    async def exchange():
        existing_logs = server_monitor.logs_snapshot()
        last_sequence = existing_logs[-1]["sequence"] if existing_logs else 0
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(
                writer,
                {
                    "kind": "file",
                    "filename": "unauthorized.bin",
                    "credentials": {"token": None},
                },
                b"not authenticated",
            )
            unauthenticated_header, _ = await read_frame(reader)
            assert unauthenticated_header["result_code"] == 401
            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "system.health",
                    "arguments": {"path": {}, "query": {}},
                    "credentials": {"token": None},
                },
            )
            health_header, health_body = await read_frame(reader)
            assert health_header["result_code"] == 200
            assert json.loads(health_body)["status"] == "ok"

            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "auth.login",
                    "arguments": {"path": {}, "query": {}},
                    "credentials": {"token": None},
                },
                json.dumps(
                    {"username": "manager", "password": "ManagerPass123!"}
                ).encode(),
            )
            login_header, login_body = await read_frame(reader)
            login_result = json.loads(login_body)
            assert login_header["result_code"] == 200
            token = login_result["access_token"]
            connected_clients = server_monitor.clients_snapshot()
            assert any(
                client["employee"] == "Quản lý"
                and client["ip"] == "127.0.0.1"
                for client in connected_clients
            )
            login_log = next(
                log
                for log in server_monitor.logs_after(last_sequence)
                if log["command"] == "auth.login"
            )
            assert login_log["duration_ms"] is not None
            assert "ManagerPass123!" not in login_log["received"]
            assert "[ĐÃ ẨN]" in login_log["received"]
            assert token not in login_log["response"]

            file_payload = b"\x00attendance backup packet\xff"
            await write_frame(
                writer,
                {
                    "kind": "file",
                    "filename": "attendance-backup.bin",
                    "credentials": {"token": token},
                },
                file_payload,
            )
            file_header, file_body = await read_frame(reader)
            file_result = json.loads(file_body)
            assert file_header["result_code"] == 200
            assert file_result == {
                "filename": "attendance-backup.bin",
                "size_bytes": len(file_payload),
                "sha256": hashlib.sha256(file_payload).hexdigest(),
            }
            file_log = next(
                log
                for log in server_monitor.logs_after(last_sequence)
                if log["command"] == "file.receive" and log["result_code"] == 200
            )
            assert str(len(file_payload)) in file_log["received"]
            assert "attendance backup packet" not in file_log["received"]

            await write_frame(
                writer,
                {
                    "kind": "file",
                    "filename": "../outside.bin",
                    "credentials": {"token": token},
                },
                file_payload,
            )
            invalid_file_header, invalid_file_body = await read_frame(reader)
            assert invalid_file_header["result_code"] == 400
            assert json.loads(invalid_file_body)["detail"] == "Tên tệp không hợp lệ"

            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "reports.attendance_xlsx",
                    "arguments": {
                        "path": {},
                        "query": {"start": "2026-01-01", "end": "2026-01-31"},
                    },
                    "credentials": {"token": token},
                },
            )
            file_header, file_payload = await read_frame(reader)
            writer.close()
            await writer.wait_closed()

            user_id = int(decode_token(token)["sub"])
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(writer, {"kind": "subscribe", "token": token})
            connected_header, _ = await read_frame(reader)
            await manager.send_user(user_id, {"type": "socket_event_test"})
            event_header, _ = await read_frame(reader)
            await write_frame(writer, {"kind": "ping"})
            pong_header, _ = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return (
                file_header,
                file_payload,
                login_header,
                connected_header,
                event_header,
                pong_header,
            )

    header, payload, login_result, connected, event, pong = asyncio.run(exchange())
    assert header["result_code"] == 200
    assert login_result["result_code"] == 200
    assert any(
        name.lower() == "content-type"
        and value.startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        for name, value in header["metadata"]
    )
    assert payload.startswith(b"PK")
    assert connected["message"]["type"] == "connected"
    assert event["message"]["type"] == "socket_event_test"
    assert pong["message"]["type"] == "pong"


def test_socket_frames_keep_binary_payload_exact():
    from socket_protocol import encode_frame, recv_frame

    sender, receiver = socket.socketpair()
    payload = b"\x00\xffbinary file payload\x00"
    try:
        sender.sendall(encode_frame({"kind": "result", "result_code": 200}, payload))
        header, received = recv_frame(receiver)
    finally:
        sender.close()
        receiver.close()
    assert header["kind"] == "result"
    assert received == payload


def test_business_handlers_are_registered_as_in_process_socket_commands():
    from app.operations.application import COMMAND_HANDLERS

    assert COMMAND_HANDLERS
    assert not any(
        hasattr(handler, "methods") or hasattr(handler, "path_format")
        for handler in COMMAND_HANDLERS
    )


def test_tcp_dispatch_awaits_async_business_handlers_on_server_loop(monkeypatch):
    from app.services import socket_dispatcher

    expected_loop = []

    async def async_handler():
        await asyncio.sleep(0)
        return {"same_loop": asyncio.get_running_loop() is expected_loop[0]}

    monkeypatch.setitem(
        socket_dispatcher._HANDLERS,
        "attendance.check_in",
        SimpleNamespace(endpoint=async_handler, status_code=201),
    )

    async def dispatch():
        expected_loop.append(asyncio.get_running_loop())
        return await socket_dispatcher.dispatch_command(
            {
                "kind": "command",
                "command": "attendance.check_in",
                "arguments": {"path": {}, "query": {}},
                "credentials": {"token": None},
            },
            b"",
            ("127.0.0.1", 43210),
        )

    response, body = asyncio.run(dispatch())

    assert response["result_code"] == 201
    assert json.loads(body) == {"same_loop": True}


def test_tcp_check_in_awaits_handler_and_broadcasts_realtime_event(
    client, employee_headers, approved_employee_device
):
    token = employee_headers["Authorization"].removeprefix("Bearer ")

    async def exchange():
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            event_reader, event_writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(event_writer, {"kind": "subscribe", "token": token})
            connected, _ = await read_frame(event_reader)
            assert connected["message"]["type"] == "connected"

            command_reader, command_writer = await asyncio.open_connection(
                "127.0.0.1", port
            )
            await write_frame(
                command_writer,
                {
                    "kind": "command",
                    "command": "attendance.check_in",
                    "arguments": {"path": {}, "query": {}},
                    "credentials": {"token": token},
                },
                json.dumps(
                    {
                        "device_fingerprint": approved_employee_device,
                        "idempotency_key": "tcp-check-in-async-handler",
                    }
                ).encode(),
            )
            response, body = await read_frame(command_reader)
            assert response["result_code"] == 201, body.decode("utf-8")
            result = json.loads(body)
            event, _ = await read_frame(event_reader)

            command_writer.close()
            event_writer.close()
            await command_writer.wait_closed()
            await event_writer.wait_closed()
            return result, event

    result, event = asyncio.run(exchange())

    assert result["check_in_at"]
    assert event["message"]["type"] == "attendance_changed"


def test_tcp_leave_create_and_cancel_await_async_handlers(client, employee_headers):
    from datetime import date, timedelta

    from app.database.session import SessionLocal
    from app.models.entities import LeaveBalance

    with SessionLocal() as db:
        leave_type_id = db.query(LeaveBalance).one().leave_type_id
    start = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 + 1)
    token = employee_headers["Authorization"].removeprefix("Bearer ")

    async def exchange():
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "leaves.create",
                    "arguments": {"path": {}, "query": {}},
                    "credentials": {"token": token},
                },
                json.dumps(
                    {
                        "leave_type_id": leave_type_id,
                        "start_date": start.isoformat(),
                        "end_date": (start + timedelta(days=1)).isoformat(),
                        "reason": "Xin nghỉ phép theo lịch gia đình",
                    }
                ).encode(),
            )
            created_header, created_body = await read_frame(reader)
            assert created_header["result_code"] == 201, created_body.decode("utf-8")
            leave_id = json.loads(created_body)["id"]

            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "leaves.cancel",
                    "arguments": {
                        "path": {"leave_id": str(leave_id)},
                        "query": {},
                    },
                    "credentials": {"token": token},
                },
            )
            cancelled_header, cancelled_body = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return created_header, cancelled_header, json.loads(cancelled_body)

    created, cancelled, result = asyncio.run(exchange())

    assert created["result_code"] == 201
    assert cancelled["result_code"] == 200
    assert result["status"] == "CANCELLED"


def test_tcp_leave_create_succeeds_if_realtime_delivery_fails(
    client, employee_headers
):
    from datetime import date, timedelta

    from app.core.security import decode_token
    from app.database.session import SessionLocal
    from app.models.entities import LeaveBalance
    from app.services.connection_manager import manager

    class BrokenSubscriber:
        async def send_json(self, _payload):
            raise RuntimeError("realtime client disconnected unexpectedly")

    with SessionLocal() as db:
        leave_type_id = db.query(LeaveBalance).one().leave_type_id
    token = employee_headers["Authorization"].removeprefix("Bearer ")
    user_id = int(decode_token(token)["sub"])
    start = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 + 1)

    async def exchange():
        await manager.connect(user_id, BrokenSubscriber(), "192.0.2.10")
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "leaves.create",
                    "arguments": {"path": {}, "query": {}},
                    "credentials": {"token": token},
                },
                json.dumps(
                    {
                        "leave_type_id": leave_type_id,
                        "start_date": start.isoformat(),
                        "end_date": start.isoformat(),
                        "reason": "Kiểm tra lỗi gửi thông báo realtime",
                    }
                ).encode(),
            )
            response, body = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return response, body

    response, body = asyncio.run(exchange())

    assert response["result_code"] == 201, body.decode("utf-8")
    assert json.loads(body)["status"] == "PENDING"
    assert not manager.connection_counts().get(user_id)


def test_tcp_core_flow_creates_account_approves_device_assigns_shift_and_checks_in_and_out():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.core.config import get_settings
    from app.database.session import SessionLocal
    from app.models.entities import Department

    with SessionLocal() as db:
        department_id = db.query(Department).filter_by(code="IT").one().id
    fingerprint = "core-flow-workstation-fingerprint"
    today = datetime.now(ZoneInfo(get_settings().work_timezone)).date()

    async def exchange():
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def request(command, *, token=None, arguments=None, payload=None):
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                await write_frame(
                    writer,
                    {
                        "kind": "command",
                        "command": command,
                        "arguments": arguments or {"path": {}, "query": {}},
                        "credentials": {"token": token},
                    },
                    json.dumps(payload).encode() if payload is not None else b"",
                )
                response, body = await read_frame(reader)
                writer.close()
                await writer.wait_closed()
                result = json.loads(body) if body else {}
                assert response["result_code"] < 400, result
                return result

            admin_login = await request(
                "auth.login",
                payload={"username": "admin", "password": "AdminPass123!"},
            )
            admin_token = admin_login["access_token"]
            employee = await request(
                "employees.create",
                token=admin_token,
                payload={
                    "employee_code": "FLOW-NV01",
                    "full_name": "Nhân viên kiểm thử luồng",
                    "email": "flow.employee@example.com",
                    "department_id": department_id,
                    "position_id": None,
                    "hire_date": today.isoformat(),
                    "username": "flowemployee",
                    "temporary_password": "FlowEmployee123!",
                    "role": "EMPLOYEE",
                },
            )
            employee_login = await request(
                "auth.login",
                payload={
                    "username": "flowemployee",
                    "password": "FlowEmployee123!",
                    "device_fingerprint": fingerprint,
                },
            )
            employee_token = employee_login["access_token"]
            device = await request(
                "devices.create",
                token=employee_token,
                payload={
                    "fingerprint": fingerprint,
                    "device_name": "Máy kiểm thử luồng chính",
                },
            )
            approved = await request(
                "devices.approve",
                token=admin_token,
                arguments={
                    "path": {"device_id": str(device["id"])},
                    "query": {"approved": True},
                },
            )
            shift = await request(
                "shifts.create",
                token=admin_token,
                payload={
                    "code": "FLOW",
                    "name": "Ca kiểm thử luồng chính",
                    "start_time": "00:00",
                    "end_time": "23:59",
                },
            )
            assignment = await request(
                "shift_assignments.create",
                token=admin_token,
                payload={
                    "employee_id": employee["id"],
                    "shift_id": shift["id"],
                    "start_date": today.isoformat(),
                    "end_date": today.isoformat(),
                    "weekdays": [today.weekday()],
                },
            )
            attendance = await request(
                "attendance.check_in",
                token=employee_token,
                payload={
                    "device_fingerprint": fingerprint,
                    "idempotency_key": "core-flow-check-in-001",
                },
            )
            await asyncio.sleep(0.01)
            checkout = await request(
                "attendance.check_out",
                token=employee_token,
                payload={
                    "device_fingerprint": fingerprint,
                    "idempotency_key": "core-flow-check-out-001",
                },
            )
            health = await request("system.health")
            return (
                approved,
                assignment,
                attendance,
                checkout,
                health,
                employee["id"],
                shift["id"],
            )

    (
        approved,
        assignment,
        attendance,
        checkout,
        health,
        employee_id,
        shift_id,
    ) = asyncio.run(exchange())

    assert approved["approved"] is True
    assert assignment["count"] == 1
    assert attendance["employee_id"] == employee_id
    assert attendance["shift_id"] == shift_id
    assert attendance["check_in_at"]
    assert checkout["id"] == attendance["id"]
    assert checkout["check_out_at"]
    assert health["status"] == "ok"


def _materialize_command_path(template):
    arguments = {}

    def substitute(match):
        name, converter = match.groups()
        value = "42" if converter == "int" else "test-value"
        arguments[name] = value
        return value

    return re.sub(r"\{([a-zA-Z_]\w*)(?::([a-zA-Z_]+))?\}", substitute, template), arguments


def test_each_business_handler_has_a_socket_command():
    from app.operations.application import COMMAND_HANDLERS

    registered_commands = {handler.command for handler in COMMAND_HANDLERS}
    assert {command for _, _, command in COMMANDS} == registered_commands

    for method, template, command in COMMANDS:
        path, path_arguments = _materialize_command_path(template)
        assert resolve_command(method, path) == (command, path_arguments)


def test_tcp_listener_rejects_an_http_request_line():
    async def exchange():
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"GET / HTTP/1.1\r\n\r\n")
            await writer.drain()
            response, _ = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return response

    response = asyncio.run(exchange())
    assert response["kind"] == "result"
    assert response["result_code"] == 400


def test_tcp_handler_failure_returns_error_and_keeps_connection_usable(monkeypatch):
    from app.services import socket_dispatcher

    calls = 0

    async def temporarily_failing_health():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("internal implementation detail")
        return {"status": "ok"}

    monkeypatch.setitem(
        socket_dispatcher._HANDLERS,
        "system.health",
        SimpleNamespace(endpoint=temporarily_failing_health, status_code=200),
    )

    async def exchange():
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            command = {
                "kind": "command",
                "command": "system.health",
                "arguments": {"path": {}, "query": {}},
                "credentials": {"token": None},
            }
            await write_frame(writer, command)
            failed_header, failed_body = await read_frame(reader)
            await write_frame(writer, command)
            recovered_header, recovered_body = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return failed_header, failed_body, recovered_header, recovered_body

    failed, error_body, recovered, success_body = asyncio.run(exchange())

    assert failed["result_code"] == 500
    assert json.loads(error_body)["detail"] == (
        "Hệ thống đang gặp sự cố. Vui lòng thử lại sau."
    )
    assert b"internal implementation detail" not in error_body
    assert recovered["result_code"] == 200
    assert json.loads(success_body) == {"status": "ok"}


def test_unexpected_socket_failure_is_logged_and_client_gets_safe_error(monkeypatch):
    from app.services import socket_server
    from app.services.server_monitor import ServerMonitor

    monitor = ServerMonitor()
    original_dispatch = socket_server._dispatch_command

    async def fail_dispatch_once(message, body, client_address):
        if message.get("command") == "system.health":
            raise RuntimeError("unexpected socket handler failure")
        return await original_dispatch(message, body, client_address)

    monkeypatch.setattr(socket_server, "_dispatch_command", fail_dispatch_once)

    async def exchange():
        async with tcp_server("127.0.0.1", 0, monitor=monitor) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(
                writer,
                {
                    "kind": "command",
                    "command": "system.health",
                    "arguments": {"path": {}, "query": {}},
                    "credentials": {"token": None},
                },
            )
            response, body = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return response, body

    response, body = asyncio.run(exchange())
    failure = next(
        entry
        for entry in monitor.logs_snapshot()
        if entry["packet_type"] == "Lỗi xử lý"
    )

    assert response["result_code"] == 500
    assert json.loads(body)["detail"] == "Hệ thống đang gặp sự cố. Vui lòng thử lại sau."
    assert "unexpected socket handler failure" not in body.decode("utf-8")
    assert failure["result_code"] == 500
    assert failure["command"] == "system.health"


def test_tcp_listener_rejects_legacy_http_style_call_packet():
    async def exchange():
        async with tcp_server("127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await write_frame(
                writer,
                {
                    "kind": "call",
                    "verb": "GET",
                    "operation": "/api/v1/health",
                },
            )
            response, _ = await read_frame(reader)
            writer.close()
            await writer.wait_closed()
            return response

    response = asyncio.run(exchange())
    assert response["kind"] == "result"
    assert response["result_code"] == 400
