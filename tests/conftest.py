import asyncio
import json
import os
import sys
from datetime import date, time
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
TEST_RUNTIME = ROOT / ".test-runtime"
TEST_RUNTIME.mkdir(exist_ok=True)
TEST_DATABASE = TEST_RUNTIME / f"test-suite-{os.getpid()}-{uuid4().hex}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DATABASE.as_posix()}"
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-key-with-at-least-32-characters"
os.environ["BACKUP_DIRECTORY"] = "test_backups"

from app.core.security import hash_password, hash_token  # noqa: E402
from app.database.session import Base, SessionLocal, engine  # noqa: E402
from app.models.entities import (  # noqa: E402
    Department,
    Device,
    Employee,
    LeaveBalance,
    LeaveType,
    Role,
    RoleName,
    Shift,
    ShiftAssignment,
    User,
)
from app.services.socket_dispatcher import dispatch_command  # noqa: E402

from socket_protocol import ProtocolError, resolve_command  # noqa: E402


class SocketTestResponse:
    def __init__(self, header: dict, body: bytes):
        self.status_code = header["result_code"]
        self.content = body
        self.headers = {
            key.lower(): value for key, value in header.get("metadata", [])
        }

    @property
    def text(self):
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content.decode("utf-8"))


class SocketTestClient:
    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        json: object = None,
        content: bytes | None = None,
        **unsupported,
    ):
        if unsupported:
            raise TypeError(f"Unsupported test request options: {', '.join(unsupported)}")
        if json is not None and content is not None:
            raise ValueError("JSON and binary content cannot be sent together")
        try:
            command, path_arguments = resolve_command(method, path)
        except ProtocolError:
            return SocketTestResponse(
                {"result_code": 404, "metadata": []},
                json_module_dumps(
                    {"detail": "Không tìm thấy dữ liệu hoặc đường dẫn yêu cầu."}
                ),
            )
        query = {}
        for key, value in (params or {}).items():
            if value is None:
                continue
            if isinstance(value, (list, tuple)):
                query[key] = [self._query_value(item) for item in value]
            else:
                query[key] = self._query_value(value)
        authorization = next(
            (
                value
                for name, value in (headers or {}).items()
                if name.lower() == "authorization"
            ),
            None,
        )
        token = authorization[7:] if isinstance(authorization, str) and authorization.startswith("Bearer ") else None
        body = (
            json_module_dumps(json)
            if json is not None
            else content or b""
        )
        response_header, response_body = asyncio.run(
            dispatch_command(
                {
                    "kind": "command",
                    "command": command,
                    "arguments": {"path": path_arguments, "query": query},
                    "credentials": {"token": token},
                },
                body,
                ("127.0.0.1", 43210),
            )
        )
        return SocketTestResponse(response_header, response_body)

    @staticmethod
    def _query_value(value):
        if isinstance(value, bool):
            return "true" if value else "false"
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return str(value)

    def get(self, path: str, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs):
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs):
        return self.request("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs):
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs):
        return self.request("DELETE", path, **kwargs)


def json_module_dumps(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        default=lambda item: item.isoformat() if hasattr(item, "isoformat") else str(item),
    ).encode("utf-8")


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_database_file():
    """Give every pytest process its own SQLite file and remove it on exit."""
    yield
    engine.dispose()
    for suffix in ("", "-shm", "-wal"):
        TEST_DATABASE.with_name(TEST_DATABASE.name + suffix).unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as db:
        roles = {}
        for role_name in RoleName:
            role = Role(name=role_name, description=role_name.value)
            db.add(role)
            roles[role_name] = role
        db.flush()
        department = Department(code="IT", name="Công nghệ")
        db.add(department)
        db.flush()
        admin_employee = Employee(
            employee_code="AD001",
            full_name="Quản trị",
            email="admin@example.local",
            department_id=department.id,
        )
        manager_employee = Employee(
            employee_code="MG001",
            full_name="Quản lý",
            email="manager@example.local",
            department_id=department.id,
        )
        employee = Employee(
            employee_code="NV001",
            full_name="Nhân viên",
            email="employee@example.local",
            department_id=department.id,
        )
        db.add_all([admin_employee, manager_employee, employee])
        db.flush()
        db.add_all(
            [
                User(
                    username="admin",
                    password_hash=hash_password("AdminPass123!"),
                    role_id=roles[RoleName.ADMIN].id,
                    employee_id=admin_employee.id,
                    is_root_admin=True,
                ),
                User(
                    username="manager",
                    password_hash=hash_password("ManagerPass123!"),
                    role_id=roles[RoleName.MANAGER].id,
                    employee_id=manager_employee.id,
                ),
                User(
                    username="employee",
                    password_hash=hash_password("EmployeePass123!"),
                    role_id=roles[RoleName.EMPLOYEE].id,
                    employee_id=employee.id,
                ),
            ]
        )
        shift = Shift(
            code="HC",
            name="Hành chính",
            start_time=time(0, 0),
            end_time=time(23, 59),
            break_minutes=0,
        )
        leave_type = LeaveType(code="AL", name="Phép năm", paid=True, deduct_balance=True)
        db.add_all([shift, leave_type])
        db.flush()
        db.add(ShiftAssignment(employee_id=employee.id, shift_id=shift.id, work_date=date.today()))
        db.add(
            LeaveBalance(
                employee_id=employee.id,
                leave_type_id=leave_type.id,
                year=date.today().year,
                allocated_days=12,
                used_days=0,
            )
        )
    yield


@pytest.fixture
def client():
    return SocketTestClient()


def login(client: SocketTestClient, username="employee", password="EmployeePass123!") -> dict:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def employee_headers(client):
    token = login(client)["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def manager_headers(client):
    token = login(client, "manager", "ManagerPass123!")["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers(client):
    token = login(client, "admin", "AdminPass123!")["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def approved_employee_device():
    fingerprint = "approved-employee-test-device"
    with SessionLocal.begin() as db:
        employee = db.query(Employee).filter_by(employee_code="NV001").one()
        db.add(
            Device(
                employee_id=employee.id,
                fingerprint_hash=hash_token(fingerprint),
                device_name="Máy kiểm thử NV001",
                approved=True,
            )
        )
    return fingerprint
