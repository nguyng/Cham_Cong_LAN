"""MOD-02 & MOD-03 Controller (MVC Controller Layer): Organization, Employees, Shifts, Assignments & Devices."""

from datetime import date

from fastapi import Request, Response

from app.api.deps import Admin, CurrentUser, Db, Manager, client_ip
from app.api.pagination import Page
from app.api.routers import organization_router
from app.schemas.api import (
    AssignmentIn,
    DepartmentIn,
    DeviceIn,
    EmployeeIn,
    EmployeeUpdate,
    PositionIn,
    ShiftIn,
)
from app.services import organization_service


@organization_router.post("/api/v1/departments", status_code=201)
def create_department(payload: DepartmentIn, request: Request, db: Db, admin: Admin):
    return organization_service.create_department_record(db, payload, admin, client_ip(request))


@organization_router.get("/api/v1/departments")
def list_departments(
    db: Db, user: CurrentUser, pagination: Page, active: bool | None = None
):
    return organization_service.query_departments(db, pagination, active)


@organization_router.put("/api/v1/departments/{department_id}")
def update_department(
    department_id: int, payload: DepartmentIn, request: Request, db: Db, admin: Admin
):
    return organization_service.update_department_record(
        db, department_id, payload, admin, client_ip(request)
    )


@organization_router.delete("/api/v1/departments/{department_id}", status_code=204)
def deactivate_department(department_id: int, db: Db, admin: Admin):
    organization_service.deactivate_department_record(db, department_id)
    return Response(status_code=204)


@organization_router.post("/api/v1/positions", status_code=201)
def create_position(payload: PositionIn, db: Db, admin: Admin):
    return organization_service.create_position_record(db, payload)


@organization_router.get("/api/v1/positions")
def list_positions(db: Db, user: CurrentUser, pagination: Page, active: bool | None = None):
    return organization_service.query_positions(db, pagination, active)


@organization_router.put("/api/v1/positions/{position_id}")
def update_position(position_id: int, payload: PositionIn, db: Db, admin: Admin):
    return organization_service.update_position_record(db, position_id, payload)


@organization_router.delete("/api/v1/positions/{position_id}", status_code=204)
def deactivate_position(position_id: int, db: Db, admin: Admin):
    organization_service.deactivate_position_record(db, position_id)
    return Response(status_code=204)


@organization_router.post("/api/v1/employees", status_code=201)
def create_employee(payload: EmployeeIn, request: Request, db: Db, admin: Admin):
    return organization_service.create_employee_record(db, payload, admin, client_ip(request))


@organization_router.get("/api/v1/employees")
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


@organization_router.put("/api/v1/employees/{employee_id}")
def update_employee(
    employee_id: int, payload: EmployeeUpdate, request: Request, db: Db, admin: Admin
):
    return organization_service.update_employee_record(
        db, employee_id, payload, admin, client_ip(request)
    )


@organization_router.patch("/api/v1/employees/{employee_id}/active")
def set_employee_active(employee_id: int, active: bool, request: Request, db: Db, admin: Admin):
    return organization_service.set_employee_active_state(
        db, employee_id, active, admin, client_ip(request)
    )


@organization_router.post("/api/v1/shifts", status_code=201)
def create_shift(payload: ShiftIn, db: Db, admin: Admin):
    return organization_service.create_shift_record(db, payload)


@organization_router.get("/api/v1/shifts")
def list_shifts(db: Db, user: CurrentUser, pagination: Page, active: bool | None = None):
    return organization_service.query_shifts(db, pagination, active)


@organization_router.put("/api/v1/shifts/{shift_id}")
def update_shift(shift_id: int, payload: ShiftIn, db: Db, admin: Admin):
    return organization_service.update_shift_record(db, shift_id, payload)


@organization_router.delete("/api/v1/shifts/{shift_id}", status_code=204)
def deactivate_shift(shift_id: int, db: Db, admin: Admin):
    organization_service.deactivate_shift_record(db, shift_id)
    return Response(status_code=204)


@organization_router.post("/api/v1/shift-assignments", status_code=201)
def assign_shift(payload: AssignmentIn, db: Db, manager_user: Manager):
    return organization_service.create_shift_assignments(db, payload, manager_user)


@organization_router.get("/api/v1/shift-assignments")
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


@organization_router.post("/api/v1/devices", status_code=201)
def register_device(payload: DeviceIn, request: Request, db: Db, user: CurrentUser):
    return organization_service.register_employee_device(db, payload, user, client_ip(request))


@organization_router.patch("/api/v1/devices/{device_id}/approve")
def approve_device(
    device_id: int,
    approved: bool,
    request: Request,
    db: Db,
    reviewer: Manager,
):
    return organization_service.set_device_approval(
        db, device_id, approved, reviewer, client_ip(request)
    )


@organization_router.get("/api/v1/devices")
def list_devices(
    db: Db,
    reviewer: Manager,
    pagination: Page,
    approved: bool | None = None,
    active: bool | None = None,
):
    return organization_service.query_devices(db, reviewer, pagination, approved, active)


@organization_router.delete("/api/v1/devices/{device_id}")
def remove_old_device(device_id: int, request: Request, db: Db, reviewer: Manager):
    return organization_service.remove_device_record(
        db, device_id, reviewer, client_ip(request)
    )


@organization_router.get("/api/v1/devices/me")
def my_devices(db: Db, user: CurrentUser, pagination: Page):
    return organization_service.query_my_devices(db, user, pagination)
