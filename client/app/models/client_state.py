"""Client MVC Model Layer: Page catalog metadata, API endpoint mapping, and display formatting rules."""

import json

from app.ui.catalog import (
    ADMIN_PAGES,
    COLUMN_LABELS,
    EMPLOYEE_PAGES,
    MANAGEMENT_NAV_SECTIONS,
    MANAGER_PAGES,
    PAGE_DESCRIPTIONS,
    PAGE_ICONS,
    STATUS_TEXT,
    TABLE_COLUMNS,
)

ENDPOINT_MAP = {
    "Lịch sử": "/api/v1/attendance",
    "Lịch làm việc": "/api/v1/shift-assignments",
    "Nghỉ phép": "/api/v1/leaves",
    "Thông báo": "/api/v1/notifications",
    "Hồ sơ cá nhân": "/api/v1/me",
    "Quản lý nhân viên": "/api/v1/employees",
    "Phòng ban": "/api/v1/departments",
    "Chức vụ": "/api/v1/positions",
    "Ca làm": "/api/v1/shifts",
    "Phân ca": "/api/v1/shift-assignments",
    "Quản lý chấm công": "/api/v1/attendance",
    "Duyệt làm thêm giờ": "/api/v1/attendance?overtime_status=PENDING",
    "Duyệt điều chỉnh": "/api/v1/attendance/adjustments?status=PENDING",
    "Duyệt nghỉ phép": "/api/v1/leaves?status=PENDING",
    "Loại nghỉ phép": "/api/v1/leave-types",
    "Quỹ phép": "/api/v1/leave-balances",
    "Cảnh báo": "/api/v1/security-alerts?status=OPEN",
    "Xác minh ngẫu nhiên": "/api/v1/random-checks",
    "Phê duyệt thiết bị": "/api/v1/devices",
    "Client kết nối": "/api/v1/clients",
    "Tài khoản": "/api/v1/users",
    "Báo cáo": "/api/v1/reports/attendance",
    "Cấu hình hệ thống": "/api/v1/settings",
    "Nhật ký": "/api/v1/audit-logs",
}

EMPTY_MESSAGES = {
    "Quản lý nhân viên": "Chưa có nhân viên phù hợp. Hãy tạo phòng ban và chức vụ trước, sau đó chọn Thêm.",
    "Phòng ban": "Chưa có phòng ban. Chọn Thêm để thiết lập cơ cấu đầu tiên.",
    "Chức vụ": "Chưa có chức vụ. Chọn Thêm để tạo danh mục chức vụ.",
    "Ca làm": "Chưa có ca làm. Chọn Thêm để khai báo thời gian và quy tắc chấm công.",
    "Phân ca": "Chưa có lịch phân ca trong phạm vi đang xem. Chọn Phân ca để tạo lịch.",
    "Loại nghỉ phép": "Chưa có loại nghỉ phép. Chọn Thêm để thiết lập chính sách phép.",
    "Quỹ phép": "Chưa cấp quỹ phép. Chọn Cấp/Cập nhật quỹ để bắt đầu.",
    "Báo cáo": "Chưa có dữ liệu công hoặc nghỉ phép trong khoảng thời gian đã chọn.",
}


def endpoint_for_page(name: str) -> str:
    return ENDPOINT_MAP.get(name, "/api/v1/health")


def empty_message_for_page(name: str) -> str:
    return EMPTY_MESSAGES.get(name, "Chưa phát sinh dữ liệu phù hợp với bộ lọc hiện tại.")


def format_cell_value(value) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "Có" if value else "Không"
    if isinstance(value, dict):
        employee = value
        if "employee_code" in employee and "full_name" in employee:
            return f"{employee['employee_code']} — {employee['full_name']}"
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "—"
    text = str(value)
    if text in STATUS_TEXT:
        return STATUS_TEXT[text]
    if "T" in text and len(text) >= 16:
        return text.replace("T", " ")[:19]
    return text


__all__ = [
    "ADMIN_PAGES",
    "COLUMN_LABELS",
    "EMPLOYEE_PAGES",
    "EMPTY_MESSAGES",
    "ENDPOINT_MAP",
    "MANAGEMENT_NAV_SECTIONS",
    "MANAGER_PAGES",
    "PAGE_DESCRIPTIONS",
    "PAGE_ICONS",
    "STATUS_TEXT",
    "TABLE_COLUMNS",
    "empty_message_for_page",
    "endpoint_for_page",
    "format_cell_value",
]
