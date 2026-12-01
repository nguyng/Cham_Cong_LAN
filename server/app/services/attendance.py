from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.common import (
    attendance_dict,
    attendance_identity,
    audit,
    enforce_employee_scope,
    ensure_employee,
    now_utc,
    validate_date_range,
)
from app.api.deps import CurrentUser, Db, Manager, client_ip, require_lan
from app.api.pagination import Page, paginated
from app.api.routers import attendance_router
from app.core.config import get_settings
from app.core.security import hash_token
from app.models.entities import (
    AttendanceAdjustment,
    AttendanceRecord,
    AttendanceStatus,
    Device,
    Employee,
    IdempotencyRecord,
    RequestStatus,
    RoleName,
    SecurityAlert,
    Shift,
    ShiftAssignment,
    User,
)
from app.schemas.api import AdjustmentIn, AttendanceAction, ReviewIn
from app.services import attendance
from app.services.geofencing import validate_attendance_location
from app.websocket.manager import manager

settings = get_settings()


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Normalize database timestamps; SQLite drops timezone metadata in tests."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def local_date(value: datetime) -> date:
    return as_utc(value).astimezone(ZoneInfo(get_settings().work_timezone)).date()


def shift_window(work_date: date, shift: Shift) -> tuple[datetime, datetime]:
    timezone = ZoneInfo(get_settings().work_timezone)
    start = datetime.combine(work_date, shift.start_time, tzinfo=timezone)
    end = datetime.combine(work_date, shift.end_time, tzinfo=timezone)
    if end <= start:
        end += timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def assignment_for_now(db: Session, employee_id: int, now: datetime) -> ShiftAssignment:
    current_work_date = local_date(now)
    candidate_dates = [current_work_date, current_work_date - timedelta(days=1)]
    rows = db.scalars(
        select(ShiftAssignment)
        .where(
            ShiftAssignment.employee_id == employee_id,
            ShiftAssignment.work_date.in_(candidate_dates),
        )
        .order_by(ShiftAssignment.work_date.desc())
    ).all()
    for assignment in rows:
        start, end = shift_window(assignment.work_date, assignment.shift)
        if start - timedelta(hours=4) <= now <= end + timedelta(hours=8):
            return assignment
    raise HTTPException(409, "Không có ca làm phù hợp tại thời điểm hiện tại")


def check_in(
    db: Session,
    employee: Employee,
    ip: str,
    device_id: int | None,
    now: datetime | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    location_accuracy_meters: float | None = None,
    geofence_distance_meters: float | None = None,
):
    now = now or utc_now()
    assignment = assignment_for_now(db, employee.id, now)
    existing = db.scalar(
        select(AttendanceRecord).where(
            AttendanceRecord.employee_id == employee.id,
            AttendanceRecord.work_date == assignment.work_date,
            AttendanceRecord.shift_id == assignment.shift_id,
        )
    )
    if existing:
        raise HTTPException(409, "Ca này đã được check-in")
    shift_start, _ = shift_window(assignment.work_date, assignment.shift)
    late = max(
        0, int((now - shift_start).total_seconds() // 60) - assignment.shift.late_grace_minutes
    )
    record = AttendanceRecord(
        employee_id=employee.id,
        shift_id=assignment.shift_id,
        work_date=assignment.work_date,
        check_in_at=now,
        check_in_ip=ip,
        check_in_latitude=latitude,
        check_in_longitude=longitude,
        check_in_accuracy_meters=location_accuracy_meters,
        check_in_geofence_distance_meters=geofence_distance_meters,
        device_id=device_id,
        status=AttendanceStatus.LATE if late else AttendanceStatus.OPEN,
        late_minutes=late,
        break_minutes=assignment.shift.break_minutes,
    )
    db.add(record)
    db.flush()
    return record


def check_out(
    db: Session,
    employee: Employee,
    ip: str,
    now: datetime | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    location_accuracy_meters: float | None = None,
    geofence_distance_meters: float | None = None,
):
    now = now or utc_now()
    record = db.scalar(
        select(AttendanceRecord)
        .where(AttendanceRecord.employee_id == employee.id, AttendanceRecord.check_out_at.is_(None))
        .order_by(AttendanceRecord.check_in_at.desc())
        .with_for_update()
    )
    if not record:
        raise HTTPException(409, "Không có ca đang mở để check-out")
    if as_utc(now) <= as_utc(record.check_in_at):
        raise HTTPException(409, "Giờ check-out phải sau giờ check-in")
    _, shift_end = shift_window(record.work_date, record.shift)
    early = max(0, int((shift_end - now).total_seconds() // 60) - record.shift.early_grace_minutes)
    elapsed = max(0, int((now - as_utc(record.check_in_at)).total_seconds() // 60))
    record.check_out_at = now
    record.check_out_ip = ip
    record.check_out_latitude = latitude
    record.check_out_longitude = longitude
    record.check_out_accuracy_meters = location_accuracy_meters
    record.check_out_geofence_distance_meters = geofence_distance_meters
    record.early_leave_minutes = early
    record.worked_minutes = max(0, elapsed - record.break_minutes)
    update_overtime(record, now, shift_end)
    if record.late_minutes and early:
        record.status = AttendanceStatus.LATE_AND_EARLY
    elif record.late_minutes:
        record.status = AttendanceStatus.LATE
    elif early:
        record.status = AttendanceStatus.EARLY_LEAVE
    else:
        record.status = AttendanceStatus.ON_TIME
    if elapsed < 10 or now > shift_end + timedelta(hours=4):
        record.suspicious = True
        db.add(
            SecurityAlert(
                employee_id=employee.id,
                alert_type="SUSPICIOUS_ATTENDANCE",
                description="Ca làm dưới 10 phút hoặc check-out ngoài khung giờ",
                evidence={"attendance_id": record.id, "elapsed_minutes": elapsed},
            )
        )
    db.flush()
    return record


def recalculate(record: AttendanceRecord):
    start, end = shift_window(record.work_date, record.shift)
    record.late_minutes = max(
        0,
        int((as_utc(record.check_in_at) - start).total_seconds() // 60)
        - record.shift.late_grace_minutes,
    )
    if not record.check_out_at:
        record.early_leave_minutes = 0
        record.status = AttendanceStatus.LATE if record.late_minutes else AttendanceStatus.OPEN
        return
    record.early_leave_minutes = max(
        0,
        int((end - as_utc(record.check_out_at)).total_seconds() // 60)
        - record.shift.early_grace_minutes,
    )
    record.worked_minutes = max(
        0,
        int((as_utc(record.check_out_at) - as_utc(record.check_in_at)).total_seconds() // 60)
        - record.break_minutes,
    )
    update_overtime(record, as_utc(record.check_out_at), end)
    if record.late_minutes and record.early_leave_minutes:
        record.status = AttendanceStatus.LATE_AND_EARLY
    elif record.late_minutes:
        record.status = AttendanceStatus.LATE
    elif record.early_leave_minutes:
        record.status = AttendanceStatus.EARLY_LEAVE
    else:
        record.status = AttendanceStatus.ON_TIME


def update_overtime(
    record: AttendanceRecord, check_out_at: datetime, shift_end: datetime
) -> None:
    """Detect time worked after the scheduled shift and invalidate stale approval."""

    overtime_minutes = max(
        0, int((as_utc(check_out_at) - as_utc(shift_end)).total_seconds() // 60)
    )
    if overtime_minutes == record.overtime_minutes:
        return
    record.overtime_minutes = overtime_minutes
    record.approved_overtime_minutes = 0
    record.overtime_status = "PENDING" if overtime_minutes else "NONE"
    record.overtime_reviewed_by = None
    record.overtime_review_note = None
    record.overtime_reviewed_at = None


@attendance_router.get("/api/v1/attendance/adjustments")
def list_adjustments(
    db: Db, user: CurrentUser, pagination: Page, status: RequestStatus | None = None
):
    query = select(AttendanceAdjustment)
    if user.role.name == RoleName.EMPLOYEE:
        query = query.where(AttendanceAdjustment.requested_by == user.id)
    elif user.role.name == RoleName.MANAGER:
        query = (
            query.join(AttendanceRecord, AttendanceAdjustment.attendance_id == AttendanceRecord.id)
            .join(Employee, AttendanceRecord.employee_id == Employee.id)
            .where(Employee.department_id == ensure_employee(user).department_id)
        )
    if status:
        query = query.where(AttendanceAdjustment.status == status)
    return paginated(
        db,
        query.order_by(AttendanceAdjustment.created_at.desc()),
        pagination,
        lambda item: {
            "id": item.id,
            "attendance_id": item.attendance_id,
            **attendance_identity(db, item.attendance_id),
            "requested_by": item.requested_by,
            "proposed_check_in": item.proposed_check_in,
            "proposed_check_out": item.proposed_check_out,
            "reason": item.reason,
            "status": item.status.value,
            "reviewed_by": item.reviewed_by,
            "review_note": item.review_note,
            "reviewed_at": item.reviewed_at,
        },
    )


@attendance_router.post("/api/v1/attendance/adjustments", status_code=201)
def request_adjustment(payload: AdjustmentIn, db: Db, user: CurrentUser):
    record = db.get(AttendanceRecord, payload.attendance_id)
    if not record:
        raise HTTPException(404, "Không tìm thấy bản ghi chấm công")
    enforce_employee_scope(db, user, record.employee_id)
    pending = db.scalar(
        select(AttendanceAdjustment.id).where(
            AttendanceAdjustment.attendance_id == record.id,
            AttendanceAdjustment.status == RequestStatus.PENDING,
        )
    )
    if pending:
        raise HTTPException(409, "Bản chấm công này đã có yêu cầu điều chỉnh đang chờ duyệt")
    item = AttendanceAdjustment(**payload.model_dump(), requested_by=user.id)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "status": item.status.value}


@attendance_router.post("/api/v1/attendance/adjustments/{adjustment_id}/review")
def review_adjustment(adjustment_id: int, payload: ReviewIn, db: Db, reviewer: Manager):
    item = db.get(AttendanceAdjustment, adjustment_id)
    if not item or item.status != RequestStatus.PENDING:
        raise HTTPException(409, "Yêu cầu không tồn tại hoặc đã xử lý")
    record = db.get(AttendanceRecord, item.attendance_id)
    if not record:
        raise HTTPException(409, "Bản ghi chấm công của yêu cầu không còn tồn tại")
    enforce_employee_scope(db, reviewer, record.employee_id)
    item.status = RequestStatus.APPROVED if payload.approve else RequestStatus.REJECTED
    item.reviewed_by = reviewer.id
    item.review_note = payload.note
    item.reviewed_at = now_utc()
    if payload.approve:
        effective_check_in = item.proposed_check_in or record.check_in_at
        effective_check_out = item.proposed_check_out or record.check_out_at
        if effective_check_out and attendance.as_utc(effective_check_out) <= attendance.as_utc(
            effective_check_in
        ):
            raise HTTPException(409, "Giờ check-out phải sau giờ check-in")
        if item.proposed_check_in:
            record.check_in_at = item.proposed_check_in
        if item.proposed_check_out:
            record.check_out_at = item.proposed_check_out
        attendance.recalculate(record)
    db.commit()
    return {"id": item.id, "status": item.status.value}


@attendance_router.post("/api/v1/attendance/{attendance_id}/overtime/review")
async def review_overtime(
    attendance_id: int,
    payload: ReviewIn,
    request: Request,
    db: Db,
    reviewer: Manager,
):
    record = db.get(AttendanceRecord, attendance_id)
    if not record:
        raise HTTPException(404, "Không tìm thấy bản ghi chấm công")
    enforce_employee_scope(db, reviewer, record.employee_id)
    if record.overtime_status != "PENDING" or record.overtime_minutes <= 0:
        raise HTTPException(409, "Bản ghi không có làm thêm giờ đang chờ duyệt")
    before = {
        "overtime_status": record.overtime_status,
        "approved_overtime_minutes": record.approved_overtime_minutes,
    }
    record.overtime_status = "APPROVED" if payload.approve else "REJECTED"
    record.approved_overtime_minutes = record.overtime_minutes if payload.approve else 0
    record.overtime_reviewed_by = reviewer.id
    record.overtime_review_note = payload.note
    record.overtime_reviewed_at = now_utc()
    audit(
        db,
        "OVERTIME_REVIEWED",
        reviewer,
        client_ip(request),
        record,
        before,
        {
            "overtime_status": record.overtime_status,
            "approved_overtime_minutes": record.approved_overtime_minutes,
        },
    )
    db.commit()
    await manager.broadcast({"type": "attendance_changed"})
    return attendance_dict(record)