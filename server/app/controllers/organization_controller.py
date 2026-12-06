"""MOD-02 & MOD-03 Controller (MVC Controller Layer): TCP commands for Organization, Employees, Shifts, Assignments & Devices."""

from datetime import date

from app.commands import CommandResponse, RequestContext
from app.operations.deps import Admin, CurrentUser, Db, Manager, client_ip
from app.operations.pagination import Page
from app.operations.registry import organization_router
from app.schemas.commands import (
    AssignmentIn,
    DepartmentIn,
    DeviceIn,
    EmployeeIn,
    EmployeeUpdate,
    PositionIn,
    ShiftIn,
)
from app.services import organization_service


@organization_router.command("departments.create", status_code=201)
def create_department(
    payload: DepartmentIn, request: RequestContext, db: Db, admin: Admin
):
    return organization_service.create_department_record(
        db, payload, admin, client_ip(request)
    )


@organization_router.command("departments.list")
def list_departments(
    db: Db, user: CurrentUser, pagination: Page, active: bool | None = None
):
    return organization_service.query_departments(db, pagination, active)


@organization_router.command("departments.update")
def update_department(
    department_id: int,
    payload: DepartmentIn,
    request: RequestContext,
    db: Db,
    admin: Admin,
):
    return organization_service.update_department_record(
        db, department_id, payload, admin, client_ip(request)
    )


@organization_router.command("departments.delete", status_code=204)
def deactivate_department(department_id: int, db: Db, admin: Admin):
    organization_service.deactivate_department_record(db, department_id)
    return CommandResponse(status_code=204)


@organization_router.command("positions.create", status_code=201)
def create_position(payload: PositionIn, db: Db, admin: Admin):
    return organization_service.create_position_record(db, payload)


@organization_router.command("positions.list")
def list_positions(
    db: Db, user: CurrentUser, pagination: Page, active: bool | None = None
):
    return organization_service.query_positions(db, pagination, active)


@organization_router.command("positions.update")
def update_position(position_id: int, payload: PositionIn, db: Db, admin: Admin):
    return organization_service.update_position_record(db, position_id, payload)


@organization_router.command("positions.delete", status_code=204)
def deactivate_position(position_id: int, db: Db, admin: Admin):
    organization_service.deactivate_position_record(db, position_id)
    return CommandResponse(status_code=204)


@organization_router.command("employees.create", status_code=201)
def create_employee(payload: EmployeeIn, request: RequestContext, db: Db, admin: Admin):
    return organization_service.create_employee_record(
        db, payload, admin, client_ip(request)
    )


@organization_router.command("employees.list")
def list_employees(
    db: Db,
    user: CurrentUser,
    pagination: Page,
    search: str | None = None,
    department_id: int | None = None,
    active: bool | None = None,
):
    return organization_service.query_employees(
        db, user, pagination, search, department_id, active
    )


@organization_router.command("employees.update")
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    request: RequestContext,
    db: Db,
    admin: Admin,
):
    return organization_service.update_employee_record(
        db, employee_id, payload, admin, client_ip(request)
    )


@organization_router.command("employees.active.update")
def set_employee_active(
    employee_id: int, active: bool, request: RequestContext, db: Db, admin: Admin
):
    return organization_service.set_employee_active_state(
        db, employee_id, active, admin, client_ip(request)
    )


@organization_router.command("shifts.create", status_code=201)
def create_shift(payload: ShiftIn, db: Db, admin: Admin):
    return organization_service.create_shift_record(db, payload)


@organization_router.command("shifts.list")
def list_shifts(
    db: Db, user: CurrentUser, pagination: Page, active: bool | None = None
):
    return organization_service.query_shifts(db, pagination, active)


@organization_router.command("shifts.update")
def update_shift(shift_id: int, payload: ShiftIn, db: Db, admin: Admin):
    return organization_service.update_shift_record(db, shift_id, payload)


@organization_router.command("shifts.delete", status_code=204)
def deactivate_shift(shift_id: int, db: Db, admin: Admin):
    organization_service.deactivate_shift_record(db, shift_id)
    return CommandResponse(status_code=204)


@organization_router.command("shift_assignments.create", status_code=201)
def assign_shift(payload: AssignmentIn, db: Db, manager_user: Manager):
    return organization_service.create_shift_assignments(db, payload, manager_user)


@organization_router.command("shift_assignments.list")
def list_assignments(
    db: Db,
    user: CurrentUser,
    pagination: Page,
    employee_id: int | None = None,
    start: date | None = None,
    end: date | None = None,
    mine: bool = False,
):
    return organization_service.query_shift_assignments(
        db, user, pagination, employee_id, start, end, mine
    )


@organization_router.command("devices.create", status_code=201)
def register_device(payload: DeviceIn, request: RequestContext, db: Db, user: CurrentUser):
    return organization_service.register_employee_device(
        db, payload, user, client_ip(request)
    )


@organization_router.command("devices.approve")
def approve_device(
    device_id: int,
    approved: bool,
    request: RequestContext,
    db: Db,
    reviewer: Manager,
):
    return organization_service.set_device_approval(
        db, device_id, approved, reviewer, client_ip(request)
    )


@organization_router.command("devices.list")
def list_devices(
    db: Db,
    reviewer: Manager,
    pagination: Page,
    approved: bool | None = None,
    active: bool | None = None,
):
    return organization_service.query_devices(db, reviewer, pagination, approved, active)


@organization_router.command("devices.delete")
def remove_old_device(device_id: int, request: RequestContext, db: Db, reviewer: Manager):
    return organization_service.remove_device_record(
        db, device_id, reviewer, client_ip(request)
    )


@organization_router.command("devices.me.list")
def my_devices(db: Db, user: CurrentUser, pagination: Page):
    return organization_service.query_my_devices(db, user, pagination)
