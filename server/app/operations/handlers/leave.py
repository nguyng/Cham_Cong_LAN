from decimal import Decimal
from threading import Lock

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.commands import CommandError, CommandResponse, RequestContext
from app.models.entities import (
    Employee,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    Notification,
    RequestStatus,
    RoleName,
    User,
)
from app.operations.common import (
    audit,
    business_days,
    business_days_by_year,
    employee_identity,
    enforce_employee_scope,
    ensure_employee,
    now_utc,
)
from app.operations.deps import Admin, CurrentUser, Db, Manager, client_ip
from app.operations.pagination import Page, paginated
from app.operations.registry import leave_router
from app.schemas.commands import LeaveBalanceIn, LeaveRequestIn, LeaveTypeIn, ReviewIn
from app.services import attendance
from app.services.connection_manager import manager

_leave_mutation_lock = Lock()


@leave_router.command("leave_types.create", status_code=201)
def create_leave_type(payload: LeaveTypeIn, db: Db, admin: Admin):
    item = LeaveType(**payload.model_dump())
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã loại nghỉ phép đã tồn tại") from None
    db.refresh(item)
    return {"id": item.id, **payload.model_dump()}


@leave_router.command("leave_types.list")
def list_leave_types(db: Db, user: CurrentUser, pagination: Page):
    return paginated(
        db,
        select(LeaveType).where(LeaveType.active.is_(True)).order_by(LeaveType.name),
        pagination,
        lambda x: {
            "id": x.id,
            "code": x.code,
            "name": x.name,
            "paid": x.paid,
            "deduct_balance": x.deduct_balance,
            "active": x.active,
        },
    )


@leave_router.command("leave_types.update")
def update_leave_type(leave_type_id: int, payload: LeaveTypeIn, db: Db, admin: Admin):
    item = db.get(LeaveType, leave_type_id)
    if not item:
        raise CommandError(404, "Không tìm thấy loại nghỉ phép")
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(409, "Mã loại nghỉ phép đã tồn tại") from None
    return {"id": item.id, **payload.model_dump(), "active": item.active}


@leave_router.command("leave_types.delete", status_code=204)
def deactivate_leave_type(leave_type_id: int, db: Db, admin: Admin):
    item = db.get(LeaveType, leave_type_id)
    if not item:
        raise CommandError(404, "Không tìm thấy loại nghỉ phép")
    item.active = False
    db.commit()
    return CommandResponse(status_code=204)


@leave_router.command("leave_balances.update")
def set_leave_balance(payload: LeaveBalanceIn, db: Db, admin: Admin):
    with _leave_mutation_lock:
        employee = db.get(Employee, payload.employee_id)
        if not employee or not employee.active:
            raise CommandError(409, "Nhân viên không tồn tại hoặc đã ngừng hoạt động")
        leave_type = db.get(LeaveType, payload.leave_type_id)
        if not leave_type or not leave_type.active:
            raise CommandError(409, "Loại nghỉ phép không tồn tại hoặc đã ngừng hoạt động")
        item = db.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == payload.employee_id,
                LeaveBalance.leave_type_id == payload.leave_type_id,
                LeaveBalance.year == payload.year,
            )
        )
        if item:
            if payload.allocated_days < item.used_days:
                raise CommandError(409, "Số ngày cấp không thể nhỏ hơn số ngày đã sử dụng")
            item.allocated_days = payload.allocated_days
        else:
            item = LeaveBalance(**payload.model_dump())
            db.add(item)
        db.commit()
        return {
            "employee_id": item.employee_id,
            "allocated_days": item.allocated_days,
            "used_days": item.used_days,
        }


@leave_router.command("leave_balances.list")
def list_leave_balances(
    db: Db,
    reviewer: Manager,
    pagination: Page,
    employee_id: int | None = None,
    year: int | None = None,
):
    query = select(LeaveBalance).join(Employee)
    if reviewer.role.name == RoleName.MANAGER:
        query = query.where(Employee.department_id == ensure_employee(reviewer).department_id)
    if employee_id:
        enforce_employee_scope(db, reviewer, employee_id)
        query = query.where(LeaveBalance.employee_id == employee_id)
    if year:
        query = query.where(LeaveBalance.year == year)
    return paginated(
        db,
        query.order_by(Employee.employee_code, LeaveBalance.year.desc()),
        pagination,
        lambda item: {
            "id": item.id,
            "employee_id": item.employee_id,
            **employee_identity(db, item.employee_id),
            "leave_type_id": item.leave_type_id,
            "leave_type_name": db.get(LeaveType, item.leave_type_id).name,
            "year": item.year,
            "allocated_days": float(item.allocated_days),
            "used_days": float(item.used_days),
            "remaining_days": float(item.allocated_days - item.used_days),
        },
    )


@leave_router.command("leaves.create", status_code=201)
async def create_leave(payload: LeaveRequestIn, db: Db, user: CurrentUser):
    with _leave_mutation_lock:
        employee = ensure_employee(user)
        leave_type = db.get(LeaveType, payload.leave_type_id)
        if not leave_type or not leave_type.active:
            raise CommandError(409, "Loại nghỉ phép không tồn tại hoặc đã ngừng hoạt động")
        days = business_days(payload.start_date, payload.end_date)
        if days <= 0:
            raise CommandError(400, "Khoảng nghỉ không có ngày làm việc")
        overlapping = db.scalar(
            select(func.count(LeaveRequest.id)).where(
                LeaveRequest.employee_id == employee.id,
                LeaveRequest.status.in_([RequestStatus.PENDING, RequestStatus.APPROVED]),
                LeaveRequest.start_date <= payload.end_date,
                LeaveRequest.end_date >= payload.start_date,
            )
        )
        if overlapping:
            raise CommandError(409, "Đã có đơn nghỉ trùng thời gian")
        item = LeaveRequest(**payload.model_dump(), employee_id=employee.id, days=days)
        db.add(item)
        db.commit()
        db.refresh(item)
    await manager.broadcast({"type": "leave_requested"})
    return {"id": item.id, "days": item.days, "status": item.status.value}


@leave_router.command("leaves.list")
def list_leaves(
    db: Db,
    user: CurrentUser,
    pagination: Page,
    status: RequestStatus | None = None,
    mine: bool = False,
):
    query = select(LeaveRequest)
    if mine:
        query = query.where(LeaveRequest.employee_id == ensure_employee(user).id)
    elif user.role.name == RoleName.EMPLOYEE:
        query = query.where(LeaveRequest.employee_id == user.employee_id)
    elif user.role.name == RoleName.MANAGER:
        query = query.join(Employee).where(
            Employee.department_id == ensure_employee(user).department_id
        )
    if status:
        query = query.where(LeaveRequest.status == status)
    return paginated(
        db,
        query.order_by(LeaveRequest.created_at.desc()),
        pagination,
        lambda x: {
            "id": x.id,
            "employee_id": x.employee_id,
            **employee_identity(db, x.employee_id),
            "leave_type_id": x.leave_type_id,
            "leave_type_name": db.get(LeaveType, x.leave_type_id).name,
            "start_date": x.start_date,
            "end_date": x.end_date,
            "days": x.days,
            "reason": x.reason,
            "status": x.status.value,
            "review_note": x.review_note,
        },
    )


@leave_router.command("leaves.cancel")
async def cancel_leave(
    leave_id: int,
    request: RequestContext,
    db: Db,
    user: CurrentUser,
):
    with _leave_mutation_lock:
        item = db.get(LeaveRequest, leave_id)
        if not item:
            raise CommandError(404, "Không tìm thấy đơn nghỉ phép")
        employee = ensure_employee(user)
        if item.employee_id != employee.id:
            raise CommandError(403, "Chỉ nhân viên tạo đơn mới được hủy đơn nghỉ phép")
        if item.status not in (RequestStatus.PENDING, RequestStatus.APPROVED):
            raise CommandError(409, "Chỉ có thể hủy đơn đang chờ hoặc đã duyệt")
        original_status = item.status
        claimed = db.execute(
            update(LeaveRequest)
            .where(
                LeaveRequest.id == item.id,
                LeaveRequest.status == original_status,
            )
            .values(status=RequestStatus.CANCELLED)
        ).rowcount
        if claimed != 1:
            db.rollback()
            raise CommandError(409, "Đơn không tồn tại hoặc trạng thái đã thay đổi")
        if original_status == RequestStatus.APPROVED:
            if item.start_date <= attendance.local_date(now_utc()):
                raise CommandError(409, "Không thể hủy đơn đã bắt đầu")
            leave_type = db.get(LeaveType, item.leave_type_id)
            if leave_type and leave_type.deduct_balance:
                for year, used_days in business_days_by_year(
                    item.start_date, item.end_date
                ).items():
                    balance = db.scalar(
                        select(LeaveBalance).where(
                            LeaveBalance.employee_id == item.employee_id,
                            LeaveBalance.leave_type_id == item.leave_type_id,
                            LeaveBalance.year == year,
                        )
                    )
                    if balance:
                        balance.used_days = max(Decimal(0), balance.used_days - used_days)
        previous_status = original_status.value
        item.status = RequestStatus.CANCELLED
        item.reviewed_by = user.id
        item.review_note = "Đơn nghỉ phép đã được hủy"
        item.reviewed_at = now_utc()
        audit(
            db,
            "LEAVE_CANCELLED",
            user,
            client_ip(request),
            item,
            before={"status": previous_status},
            after={"status": RequestStatus.CANCELLED.value},
        )
        db.commit()
    await manager.broadcast({"type": "leave_cancelled"})
    return {"id": item.id, "status": item.status.value}


@leave_router.command("leaves.review")
async def review_leave(leave_id: int, payload: ReviewIn, db: Db, reviewer: Manager):
    with _leave_mutation_lock:
        item = db.get(LeaveRequest, leave_id)
        if not item or item.status != RequestStatus.PENDING:
            raise CommandError(409, "Đơn không tồn tại hoặc đã xử lý")
        if reviewer.role.name == RoleName.MANAGER:
            employee = db.get(Employee, item.employee_id)
            if employee.department_id != ensure_employee(reviewer).department_id:
                raise CommandError(403, "Ngoài phạm vi phòng ban")
        next_status = RequestStatus.APPROVED if payload.approve else RequestStatus.REJECTED
        claimed = db.execute(
            update(LeaveRequest)
            .where(
                LeaveRequest.id == item.id,
                LeaveRequest.status == RequestStatus.PENDING,
            )
            .values(status=next_status)
        ).rowcount
        if claimed != 1:
            db.rollback()
            raise CommandError(409, "Đơn không tồn tại hoặc đã xử lý")
        item.status = next_status
        if payload.approve:
            leave_type = db.get(LeaveType, item.leave_type_id)
            if leave_type.deduct_balance:
                required_by_year: dict[int, Decimal] = {}
                for year, required_days in business_days_by_year(
                    item.start_date, item.end_date
                ).items():
                    balance = db.scalar(
                        select(LeaveBalance)
                        .where(
                            LeaveBalance.employee_id == item.employee_id,
                            LeaveBalance.leave_type_id == item.leave_type_id,
                            LeaveBalance.year == year,
                        )
                    )
                    if not balance or balance.allocated_days - balance.used_days < required_days:
                        raise CommandError(409, f"Số ngày phép còn lại của năm {year} không đủ")
                    required_by_year[year] = required_days
                for year, required_days in required_by_year.items():
                    affected = db.execute(
                        update(LeaveBalance)
                        .where(
                            LeaveBalance.employee_id == item.employee_id,
                            LeaveBalance.leave_type_id == item.leave_type_id,
                            LeaveBalance.year == year,
                            LeaveBalance.allocated_days
                            - LeaveBalance.used_days
                            >= required_days,
                        )
                        .values(used_days=LeaveBalance.used_days + required_days)
                    ).rowcount
                    if affected != 1:
                        db.rollback()
                        raise CommandError(
                            409,
                            f"Số ngày phép còn lại của năm {year} không đủ",
                        )
            item.status = RequestStatus.APPROVED
        else:
            item.status = RequestStatus.REJECTED
        item.reviewed_by = reviewer.id
        item.review_note = payload.note
        item.reviewed_at = now_utc()
        employee_user = db.scalar(select(User).where(User.employee_id == item.employee_id))
        if employee_user:
            db.add(
                Notification(
                    user_id=employee_user.id,
                    title="Kết quả đơn nghỉ phép",
                    message=f"Đơn #{item.id}: {item.status.value}. {payload.note}",
                    category="LEAVE",
                )
            )
        db.commit()
    if employee_user:
        await manager.send_user(
            employee_user.id,
            {"type": "leave_reviewed", "leave_id": item.id, "status": item.status.value},
        )
    return {"id": item.id, "status": item.status.value}
