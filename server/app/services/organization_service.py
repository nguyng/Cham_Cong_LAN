"""MOD-02 & MOD-03 Service (Model Layer): Organization, HR, Shifts, Shift Assignments, and Devices."""

from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.commands import CommandError
from app.core.security import hash_password, hash_token
from app.models.entities import (
    AttendanceRecord,
    Department,
    Device,
    Employee,
    LoginSession,
    Position,
    Role,
    RoleName,
    Shift,
    ShiftAssignment,
    User,
)
from app.operations.common import (
    audit,
    employee_dict,
    employee_identity,
    enforce_employee_scope,
    ensure_employee,
    now_utc,
    protect_admin_continuity,
    protect_root_admin,
    validate_date_range,
)
from app.operations.pagination import Pagination, paginated
from app.schemas.commands import (
    AssignmentIn,
    DepartmentIn,
    DeviceIn,
    EmployeeIn,
    EmployeeUpdate,
    PositionIn,
    ShiftIn,
)
from app.services.hard_delete import hard_delete_record


def validate_employee_references(
    db: Session, department_id: int | None, position_id: int | None
) -> None:
    if department_id is not None:
        department = db.get(Department, department_id)
        if not department or not department.active:
            raise CommandError(409, "Phòng ban không tồn tại hoặc đã ngừng hoạt động")
    if position_id is not None:
        position = db.get(Position, position_id)
        if not position or not position.active:
            raise CommandError(409, "Chức vụ không tồn tại hoặc đã ngừng hoạt động")


def validate_department_manager(
    db: Session,
    department_id: int | None,
    manager_employee_id: int | None,
) -> None:
    if manager_employee_id is None:
        return
    manager = db.get(Employee, manager_employee_id)
    if not manager or not manager.active:
        raise CommandError(409, "Người quản lý không tồn tại hoặc đã ngừng hoạt động")
    if department_id is not None and manager.department_id != department_id:
        raise CommandError(409, "Người quản lý phải thuộc phòng ban đang cập nhật")


def create_department_record(
    db: Session, payload: DepartmentIn, admin: User, ip: str
) -> dict:
    if payload.manager_employee_id is not None:
        validate_department_manager(db, None, payload.manager_employee_id)
        raise CommandError(
            409,
            "Hãy gán người quản lý sau khi đã tạo và liên kết nhân viên vào phòng ban",
        )
    item = Department(**payload.model_dump())
    db.add(item)
    try:
        db.flush()
        audit(
            db,
            "DEPARTMENT_CREATED",
            admin,
            ip,
            item,
            after=payload.model_dump(mode="json"),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã hoặc tên phòng ban đã tồn tại") from None
    db.refresh(item)
    return {"id": item.id, **payload.model_dump()}


def query_departments(
    db: Session, pagination: Pagination, active: bool | None = None
):
    query = select(Department)
    if active is not None:
        query = query.where(Department.active.is_(active))
    return paginated(
        db,
        query.order_by(Department.name),
        pagination,
        lambda item: {
            "id": item.id,
            "code": item.code,
            "name": item.name,
            "manager_employee_id": item.manager_employee_id,
            "manager_name": employee_identity(db, item.manager_employee_id)["full_name"],
            "active": item.active,
        },
    )


def update_department_record(
    db: Session, department_id: int, payload: DepartmentIn, admin: User, ip: str
) -> dict:
    item = db.get(Department, department_id)
    if not item:
        raise CommandError(404, "Không tìm thấy phòng ban")
    validate_department_manager(db, item.id, payload.manager_employee_id)
    before = {"code": item.code, "name": item.name, "manager_employee_id": item.manager_employee_id}
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    audit(
        db,
        "DEPARTMENT_UPDATED",
        admin,
        ip,
        item,
        before,
        payload.model_dump(mode="json"),
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã hoặc tên phòng ban đã tồn tại") from None
    return {"id": item.id, **payload.model_dump(), "active": item.active}


def deactivate_department_record(db: Session, department_id: int) -> None:
    item = db.get(Department, department_id)
    if not item:
        raise CommandError(404, "Không tìm thấy phòng ban")
    item.active = False
    db.commit()


def create_position_record(db: Session, payload: PositionIn) -> dict:
    item = Position(**payload.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Chức vụ đã tồn tại") from None
    db.refresh(item)
    return {"id": item.id, **payload.model_dump()}


def query_positions(
    db: Session, pagination: Pagination, active: bool | None = None
):
    query = select(Position)
    if active is not None:
        query = query.where(Position.active.is_(active))
    return paginated(
        db,
        query.order_by(Position.name),
        pagination,
        lambda x: {"id": x.id, "code": x.code, "name": x.name, "active": x.active},
    )


def update_position_record(db: Session, position_id: int, payload: PositionIn) -> dict:
    item = db.get(Position, position_id)
    if not item:
        raise CommandError(404, "Không tìm thấy chức vụ")
    item.code, item.name = payload.code, payload.name
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã hoặc tên chức vụ đã tồn tại") from None
    return {"id": item.id, "code": item.code, "name": item.name, "active": item.active}


def deactivate_position_record(db: Session, position_id: int) -> None:
    item = db.get(Position, position_id)
    if not item:
        raise CommandError(404, "Không tìm thấy chức vụ")
    item.active = False
    db.commit()


def create_employee_record(
    db: Session, payload: EmployeeIn, admin: User, ip: str
) -> dict:
    validate_employee_references(db, payload.department_id, payload.position_id)
    role = db.scalar(select(Role).where(Role.name == RoleName(payload.role)))
    if not role:
        raise CommandError(409, "Chưa khởi tạo vai trò hệ thống")
    employee_data = payload.model_dump(exclude={"username", "temporary_password", "role"})
    item = Employee(**employee_data)
    try:
        db.add(item)
        db.flush()
        user = User(
            username=payload.username,
            password_hash=hash_password(payload.temporary_password),
            role_id=role.id,
            employee_id=item.id,
        )
        db.add(user)
        audit(
            db,
            "EMPLOYEE_CREATED",
            admin,
            ip,
            item,
            after=payload.model_dump(exclude={"temporary_password"}, mode="json"),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã nhân viên, email hoặc username đã tồn tại") from None
    db.refresh(item)
    return employee_dict(item)


def query_employees(
    db: Session,
    user: User,
    pagination: Pagination,
    search: str | None = None,
    department_id: int | None = None,
    active: bool | None = None,
):
    query = select(Employee)
    if user.role.name == RoleName.EMPLOYEE:
        query = query.where(Employee.id == user.employee_id)
    elif user.role.name == RoleName.MANAGER:
        query = query.where(Employee.department_id == ensure_employee(user).department_id)
    if search:
        query = query.where(
            or_(
                Employee.full_name.contains(search),
                Employee.employee_code.contains(search),
                Employee.email.contains(search),
            )
        )
    if department_id:
        query = query.where(Employee.department_id == department_id)
    if active is not None:
        query = query.where(Employee.active == active)
    return paginated(db, query.order_by(Employee.full_name), pagination, employee_dict)


def update_employee_record(
    db: Session, employee_id: int, payload: EmployeeUpdate, admin: User, ip: str
) -> dict:
    item = db.get(Employee, employee_id)
    if not item:
        raise CommandError(404, "Không tìm thấy nhân viên")
    linked_user = db.scalar(select(User).where(User.employee_id == item.id))
    if linked_user:
        protect_root_admin(linked_user, admin)
    validate_employee_references(db, payload.department_id, payload.position_id)
    before = employee_dict(item)
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    audit(
        db,
        "EMPLOYEE_UPDATED",
        admin,
        ip,
        item,
        before,
        payload.model_dump(mode="json"),
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Email đã thuộc nhân viên khác") from None
    return employee_dict(item)


def set_employee_active_state(
    db: Session, employee_id: int, active: bool, admin: User, ip: str
) -> dict:
    item = db.get(Employee, employee_id)
    if not item:
        raise CommandError(404, "Không tìm thấy nhân viên")
    before = {"active": item.active}
    user = db.scalar(select(User).where(User.employee_id == item.id))
    if user:
        protect_root_admin(user, admin)
    if not active:
        open_attendance = db.scalar(
            select(func.count(AttendanceRecord.id)).where(
                AttendanceRecord.employee_id == item.id,
                AttendanceRecord.check_out_at.is_(None),
            )
        )
        if open_attendance:
            raise CommandError(409, "Nhân viên đang có ca mở; hãy check-out trước khi vô hiệu hóa")
    if user and item.active and not active:
        protect_admin_continuity(db, user, admin)
    item.active = active
    if user:
        user.active = active
        if not active:
            db.query(LoginSession).filter(
                LoginSession.user_id == user.id,
                LoginSession.revoked_at.is_(None),
            ).update({LoginSession.revoked_at: now_utc()})
    audit(db, "EMPLOYEE_STATUS_CHANGED", admin, ip, item, before, {"active": active})
    db.commit()
    return employee_dict(item)


def create_shift_record(db: Session, payload: ShiftIn) -> dict:
    item = Shift(**payload.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã ca đã tồn tại") from None
    db.refresh(item)
    return {"id": item.id, **payload.model_dump()}


def query_shifts(
    db: Session, pagination: Pagination, active: bool | None = None
):
    query = select(Shift)
    if active is not None:
        query = query.where(Shift.active.is_(active))
    return paginated(
        db,
        query.order_by(Shift.name),
        pagination,
        lambda x: {
            "id": x.id,
            "code": x.code,
            "name": x.name,
            "start_time": x.start_time,
            "end_time": x.end_time,
            "break_minutes": x.break_minutes,
            "late_grace_minutes": x.late_grace_minutes,
            "early_grace_minutes": x.early_grace_minutes,
            "active": x.active,
        },
    )


def update_shift_record(db: Session, shift_id: int, payload: ShiftIn) -> dict:
    item = db.get(Shift, shift_id)
    if not item:
        raise CommandError(404, "Không tìm thấy ca làm")
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã ca đã tồn tại") from None
    return {"id": item.id, **payload.model_dump(), "active": item.active}


def deactivate_shift_record(db: Session, shift_id: int) -> None:
    item = db.get(Shift, shift_id)
    if not item:
        raise CommandError(404, "Không tìm thấy ca làm")
    item.active = False
    db.commit()


def create_shift_assignments(
    db: Session, payload: AssignmentIn, manager_user: User
) -> dict:
    employee = enforce_employee_scope(db, manager_user, payload.employee_id)
    if not employee.active:
        raise CommandError(409, "Nhân viên đã ngừng hoạt động")
    shift = db.get(Shift, payload.shift_id)
    if not shift or not shift.active:
        raise CommandError(409, "Ca làm không tồn tại hoặc đã ngừng hoạt động")
    results = []
    conflicts = []
    planned_dates = []
    for offset in range((payload.end_date - payload.start_date).days + 1):
        work_date = payload.start_date + timedelta(days=offset)
        if work_date.weekday() not in payload.weekdays:
            continue
        planned_dates.append(work_date)
        existing = db.scalar(
            select(ShiftAssignment).where(
                ShiftAssignment.employee_id == payload.employee_id,
                ShiftAssignment.work_date == work_date,
            )
        )
        if existing and existing.shift_id != payload.shift_id:
            conflicts.append(work_date)
    if not planned_dates:
        raise CommandError(400, "Khoảng ngày không chứa thứ làm việc đã chọn")
    if conflicts:
        conflict_dates = ", ".join(work_date.strftime("%d/%m/%Y") for work_date in conflicts)
        raise CommandError(
            409,
            f"Ngày trùng lịch: {conflict_dates}. Hãy bỏ hoặc chọn lại ngày này.",
        )
    for work_date in planned_dates:
        existing = db.scalar(
            select(ShiftAssignment).where(
                ShiftAssignment.employee_id == payload.employee_id,
                ShiftAssignment.work_date == work_date,
            )
        )
        if existing:
            continue
        item = ShiftAssignment(
            employee_id=payload.employee_id, shift_id=payload.shift_id, work_date=work_date
        )
        db.add(item)
        results.append(work_date)
    db.commit()
    return {"assigned_dates": results, "count": len(results)}


def query_shift_assignments(
    db: Session,
    user: User,
    pagination: Pagination,
    employee_id: int | None = None,
    start: date | None = None,
    end: date | None = None,
    mine: bool = False,
):
    validate_date_range(start, end)
    query = select(ShiftAssignment)
    if mine:
        query = query.where(ShiftAssignment.employee_id == ensure_employee(user).id)
    elif user.role.name == RoleName.EMPLOYEE:
        target = employee_id or ensure_employee(user).id
        enforce_employee_scope(db, user, target)
        query = query.where(ShiftAssignment.employee_id == target)
    elif user.role.name == RoleName.MANAGER:
        query = query.join(Employee).where(
            Employee.department_id == ensure_employee(user).department_id
        )
        if employee_id:
            enforce_employee_scope(db, user, employee_id)
            query = query.where(ShiftAssignment.employee_id == employee_id)
    elif employee_id:
        enforce_employee_scope(db, user, employee_id)
        query = query.where(ShiftAssignment.employee_id == employee_id)
    if start:
        query = query.where(ShiftAssignment.work_date >= start)
    if end:
        query = query.where(ShiftAssignment.work_date <= end)
    return paginated(
        db,
        query.order_by(ShiftAssignment.work_date.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "employee_id": x.employee_id,
            "employee_code": x.employee.employee_code,
            "full_name": x.employee.full_name,
            "shift_id": x.shift_id,
            "shift_name": x.shift.name,
            "work_date": x.work_date,
        },
    )


def register_employee_device(
    db: Session, payload: DeviceIn, user: User, ip: str
) -> dict:
    employee = ensure_employee(user)
    fingerprint_hash = hash_token(payload.fingerprint)
    existing = db.scalar(
        select(Device).where(
            Device.employee_id == employee.id,
            Device.fingerprint_hash == fingerprint_hash,
        )
    )
    if existing:
        existing.device_name = payload.device_name
        if not existing.active:
            existing.active = True
            existing.approved = False
        existing.last_ip = ip
        existing.last_seen_at = now_utc()
        db.commit()
        return {"id": existing.id, "approved": existing.approved}
    item = Device(
        employee_id=employee.id,
        fingerprint_hash=fingerprint_hash,
        device_name=payload.device_name,
        last_ip=ip,
        last_seen_at=now_utc(),
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Device).where(
                Device.employee_id == employee.id,
                Device.fingerprint_hash == fingerprint_hash,
            )
        )
        if existing:
            return {"id": existing.id, "approved": existing.approved}
        raise CommandError(409, "Không thể đăng ký thiết bị") from None
    db.refresh(item)
    return {"id": item.id, "approved": item.approved}


def set_device_approval(
    db: Session, device_id: int, approved: bool, reviewer: User, ip: str
) -> dict:
    item = db.get(Device, device_id)
    if not item:
        raise CommandError(404, "Không tìm thấy thiết bị")
    enforce_employee_scope(db, reviewer, item.employee_id)
    if approved and not item.active:
        raise CommandError(409, "Thiết bị đã bị xóa; nhân viên phải đăng ký lại trước khi duyệt")
    if not approved:
        open_attendance = db.scalar(
            select(func.count(AttendanceRecord.id)).where(
                AttendanceRecord.device_id == item.id,
                AttendanceRecord.check_out_at.is_(None),
            )
        )
        if open_attendance:
            raise CommandError(409, "Thiết bị đang được dùng cho ca mở; hãy check-out trước khi thu hồi")
    before = {"approved": item.approved}
    item.approved = approved
    audit(
        db,
        "DEVICE_APPROVAL_CHANGED",
        reviewer,
        ip,
        item,
        before=before,
        after={"approved": approved},
    )
    db.commit()
    return {"id": item.id, "approved": item.approved}


def query_devices(
    db: Session,
    reviewer: User,
    pagination: Pagination,
    approved: bool | None = None,
    active: bool | None = None,
):
    query = select(Device)
    if reviewer.role.name == RoleName.MANAGER:
        query = query.join(Employee).where(
            Employee.department_id == ensure_employee(reviewer).department_id
        )
    if approved is not None:
        query = query.where(Device.approved.is_(approved))
    if active is not None:
        query = query.where(Device.active.is_(active))
    return paginated(
        db,
        query.order_by(Device.created_at.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "employee_id": x.employee_id,
            **employee_identity(db, x.employee_id),
            "device_name": x.device_name,
            "approved": x.approved,
            "active": x.active,
            "last_ip": x.last_ip,
            "last_seen_at": x.last_seen_at,
        },
    )


def remove_device_record(
    db: Session, device_id: int, reviewer: User, ip: str
) -> dict:
    item = db.get(Device, device_id)
    if not item:
        raise CommandError(404, "Không tìm thấy thiết bị")
    enforce_employee_scope(db, reviewer, item.employee_id)
    open_attendance = db.scalar(
        select(func.count(AttendanceRecord.id)).where(
            AttendanceRecord.device_id == item.id,
            AttendanceRecord.check_out_at.is_(None),
        )
    )
    if open_attendance:
        raise CommandError(409, "Thiết bị đang được dùng cho ca mở; hãy check-out trước khi xóa")
    before = {
        "employee_id": item.employee_id,
        "device_name": item.device_name,
        "approved": item.approved,
        "active": item.active,
    }
    audit(
        db,
        "DEVICE_REMOVED",
        reviewer,
        ip,
        item,
        before=before,
        after={"deleted": True},
    )
    hard_delete_record(db, item)
    db.commit()
    return {"id": device_id, "deleted": True, "archived": False}


def query_my_devices(db: Session, user: User, pagination: Pagination):
    employee = ensure_employee(user)
    return paginated(
        db,
        select(Device).where(Device.employee_id == employee.id).order_by(Device.created_at.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "device_name": x.device_name,
            "approved": x.approved,
            "active": x.active,
            "last_ip": x.last_ip,
            "last_seen_at": x.last_seen_at,
        },
    )
