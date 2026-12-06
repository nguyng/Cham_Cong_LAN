import os
import subprocess
import sys
from pathlib import Path


def test_all_ui_pages_and_typed_dialog_construct():
    root = Path(__file__).resolve().parents[1]
    script = r"""
from datetime import datetime
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QScrollArea, QTableWidget
import app.timezone as app_timezone
from app.network.realtime import RealtimeThread
from app.timezone import APP_TIMEZONE_NAME, local_today
from app.ui.dialogs import Field, FormDialog
from app.ui.login import LoginDialog
from app.ui.main_window import ADMIN_PAGES, EMPLOYEE_PAGES, MANAGER_PAGES, TABLE_COLUMNS, MainWindow

RealtimeThread.start = lambda self: None
class DummyApi:
    role = "ADMIN"
    local_server = True
    device_registration_pending = False
    config = {"server_host": "127.0.0.1", "server_port": 8000}
    token = None
    def __init__(self):
        self.calls = []
        self.attendance_items = []
        self.assignment_items = []
    def clear_session(self):
        self.token = None
        self.role = None
        self.employee_id = None
        self.device_registration_pending = False
    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if path == "/api/v1/dashboard":
            return {"present": 0, "late": 0, "pending_leave": 0, "open_alerts": 0}
        if path == "/api/v1/attendance":
            return {"items": self.attendance_items, "pagination": {"page": 1, "pages": 1, "total": len(self.attendance_items)}}
        if path == "/api/v1/shift-assignments":
            return {"items": self.assignment_items, "pagination": {"page": 1, "pages": 1, "total": len(self.assignment_items)}}
        if path == "/api/v1/employees":
            return [{"id": 7, "employee_code": "NV007", "full_name": "Nhân viên bảy", "active": True}]
        if method == "POST" and path == "/api/v1/random-checks/7":
            return {"id": 99}
        if path == "/api/v1/payroll":
            return {
                "summary": {"total_payroll": 0, "total_base": 0, "total_bonus": 0, "bonus_recipients": 0, "employee_count": 0},
                "monthly_chart": [{"label": f"T{i:02d}", "base": 0, "bonus": 0} for i in range(1, 13)],
                "top_earners": [],
                "items": [],
                "pagination": {"page": 1, "pages": 1, "total": 0},
            }
        if path == "/api/v1/me/payroll":
            return {"year": kwargs["params"]["year"], "month": kwargs["params"].get("month"), "item": None}
        return []

app = QApplication([])
app_timezone.local_now = lambda: datetime(
    2026, 11, 18, 2, 0, tzinfo=app_timezone.APP_TIMEZONE
)
class LoginApi:
    server_address = "127.0.0.1:8000"
    def __init__(self):
        self.login_args = None
    def login(self, username, password, register_device=True):
        self.login_args = (username, password, register_device)
admin_login_api = LoginApi()
admin_login = LoginDialog(admin_login_api, admin_only=True)
admin_login.username.setText("manage")
admin_login.password.setText("123456")
admin_login.submit()
assert admin_login_api.login_args == ("manage", "123456", False)
admin_login.close()
user_api = DummyApi()
window = MainWindow(user_api)
assert window.page_names == EMPLOYEE_PAGES
assert window.stack.count() == len(EMPLOYEE_PAGES)
assert "Bảng lương của tôi" in window.page_names
assert window.personal_payroll_year.property("payrollPeriodSelector") is True
assert window.personal_payroll_month.property("payrollPeriodSelector") is True
assert not window.personal_payroll_year.itemIcon(0).isNull()
assert not window.personal_payroll_month.itemIcon(0).isNull()
assert not window.personal_payroll_apply_button.icon().isNull()
assert not window.personal_payroll_refresh_button.icon().isNull()
assert "ip_addresses" in TABLE_COLUMNS["Client kết nối"]
labels = {button.text() for button in window.findChildren(QPushButton)}
assert any("CHECK-IN" in label for label in labels)
assert any("CHECK-OUT" in label for label in labels)
assert {"Tạo đơn", "Hủy đơn", "Trang sau", "Đăng xuất"} <= labels
assert "Sao lưu" not in labels
window.refresh_attendance_panel()
mine_calls = [kwargs for _, path, kwargs in user_api.calls if path in ("/api/v1/attendance", "/api/v1/shift-assignments")]
assert mine_calls and all(call["params"]["mine"] is True for call in mine_calls)
history_table = next(
    table
    for table in window.findChildren(QTableWidget)
    if table.property("page_name") == "Lịch sử"
)
window.load_table(history_table, window.endpoint_for("Lịch sử"))
history_call = next(
    kwargs
    for _, path, kwargs in reversed(user_api.calls)
    if path == "/api/v1/attendance"
)
assert history_call["params"]["mine"] is True
window.load_personal_payroll()
personal_payroll_calls = [
    kwargs for _, path, kwargs in user_api.calls if path == "/api/v1/me/payroll"
]
assert personal_payroll_calls
assert all("employee_id" not in call["params"] for call in personal_payroll_calls)
today = local_today().isoformat()
user_api.assignment_items = [{
    "shift_name": "Ca sáng",
    "work_date": today,
    "shift_start_time": "08:00",
    "shift_end_time": "17:00",
}]
window.refresh_attendance_panel()
assert not window.check_in_button.isEnabled()
assert "chỉ được phép trong giờ ca" in window.attendance_notice.text()
app_timezone.local_now = lambda: datetime(
    2026, 11, 18, 8, 0, tzinfo=app_timezone.APP_TIMEZONE
)
window.refresh_attendance_panel()
assert window.check_in_button.isEnabled()
assert hasattr(window, "attendance_summary")
assert hasattr(window, "attendance_location")
assert hasattr(window, "show_random_check")
weekly_table = window.weekly_shift_table
assert weekly_table is not None
assert weekly_table.columnCount() == 8
assert [weekly_table.horizontalHeaderItem(i).text() for i in range(8)] == [
    "Nhân viên",
    "Thứ Hai",
    "Thứ Ba",
    "Thứ Tư",
    "Thứ Năm",
    "Thứ Sáu",
    "Thứ Bảy",
    "Chủ Nhật",
]
assert window.weekly_shift_week_start.weekday() == 0
from datetime import date
window.show_week_containing(date(2026, 11, 25))
assert window.weekly_shift_week_start == date(2026, 11, 23)
assert APP_TIMEZONE_NAME == "Asia/Ho_Chi_Minh"
assert MainWindow.format_cell("2026-11-13T00:00:00Z") == "13/11/2026 07:00:00"
user_api.attendance_items = [{
    "id": 10,
    "work_date": today,
    "shift_id": 5,
    "shift_name": "Ca sáng",
    "shift_start_time": "08:00",
    "shift_end_time": "17:00",
    "check_in_at": "2026-11-13T01:20:00Z",
    "check_out_at": "2026-11-13T01:20:30Z",
    "worked_minutes": 0,
    "late_minutes": 20,
    "is_late": True,
    "status": "LATE",
}]
window.refresh_attendance_panel()
assert window.attendance_summary["shift"].text() == "Ca sáng • 08:00–17:00"
assert window.attendance_summary["check_in"].text() == "08:20"
assert window.attendance_summary["check_out"].text() == "08:20"
assert window.attendance_summary["worked"].text() == "0 giờ 00 phút"
assert "ĐI MUỘN" in window.attendance_status.text()
assert "20 phút" in window.attendance_notice.text()
stale_open_record = {
    "id": 9,
    "work_date": today,
    "shift_id": 4,
    "shift_name": "Ca cũ",
    "shift_start_time": "07:00",
    "shift_end_time": "15:00",
    "check_in_at": "2026-11-18T00:00:00Z",
    "check_out_at": None,
    "worked_minutes": 0,
    "status": "OPEN",
}
checked_out_record = {
    "id": 11,
    "work_date": today,
    "shift_id": 5,
    "shift_name": "Ca sáng",
    "shift_start_time": "08:00",
    "shift_end_time": "17:00",
    "check_in_at": "2026-11-18T01:00:00Z",
    "check_out_at": "2026-11-18T08:45:00Z",
    "worked_minutes": 465,
    "late_minutes": 0,
    "is_late": False,
    "status": "ON_TIME",
}
user_api.assignment_items = [{
    "shift_id": 5,
    "shift_name": "Ca sáng",
    "work_date": today,
    "shift_start_time": "08:00",
    "shift_end_time": "17:00",
}]
user_api.attendance_items = [stale_open_record, checked_out_record]
window.refresh_attendance_panel(preferred_record=checked_out_record)
assert window.attendance_summary["check_in"].text() == "08:00"
assert window.attendance_summary["check_out"].text() == "15:45"
assert window.attendance_summary["worked"].text() == "7 giờ 45 phút"
window.refresh_attendance_panel()
assert window.attendance_summary["check_out"].text() == "15:45"
assert window.attendance_summary["worked"].text() == "7 giờ 45 phút"
attendance_calls = [kwargs for _, path, kwargs in user_api.calls if path == "/api/v1/attendance"]
from datetime import date, timedelta
assert attendance_calls[-1]["params"]["start"] == (date.fromisoformat(today) - timedelta(days=1)).isoformat()
assert attendance_calls[-1]["params"]["end"] == today
user_buttons = {button.text(): button for button in window.findChildren(QPushButton)}
assert not user_buttons["Yêu cầu điều chỉnh"].icon().isNull()
assert not user_buttons["Đánh dấu đã đọc"].icon().isNull()
assert window.theme_button.text() == "Chế độ tối"
light_chart_theme = window.dashboard_chart.theme()
window.toggle_theme()
assert window.dark is True
assert window.theme_button.text() == "Chế độ sáng"
assert window.dashboard_chart.theme() != light_chart_theme
assert "QWidget { background: #08111F; color: #E5E7EB; }" in window.styleSheet()
window.toggle_theme()
assert window.dark is False
assert window.theme_button.text() == "Chế độ tối"
assert window.dashboard_chart.theme() == light_chart_theme
window.resize(900, 600)
window.show_page(EMPLOYEE_PAGES.index("Chấm công"))
window.show()
app.processEvents()
assert window.stack.currentWidget().objectName() == "pageScroll"
assert window.check_in_button.parentWidget() is window.check_out_button.parentWidget()
assert not window.check_in_button.geometry().intersects(window.check_out_button.geometry())
assert window.check_in_button.geometry().bottom() < window.check_out_button.geometry().top()
dialog = FormDialog("Test", [Field("name", "Tên", value="Nhân viên"), Field("days", "Ngày", "int", value=2), Field("quota", "Quỹ", "decimal", value=12.5), Field("paid", "Có lương", "bool", value=True), Field("role", "Vai trò", "choice", options=[("Employee", "EMPLOYEE")])])
assert dialog.values() == {"name": "Nhân viên", "days": 2, "quota": 12.5, "paid": True, "role": "EMPLOYEE"}
dialog.close()
weekdays = FormDialog("Ngày làm", [Field("weekdays", "Ngày", "weekdays", [0, 2, 4])])
assert weekdays.values() == {"weekdays": [0, 2, 4]}
weekdays.close()
date_range = FormDialog("Khoảng ngày", [
    Field("start_date", "Từ ngày", "date", "2026-11-21"),
    Field("end_date", "Đến ngày", "date", "2026-11-27"),
])
assert date_range.values() == {
    "start_date": "2026-11-21",
    "end_date": "2026-11-27",
}
validation_messages = []
original_warning = QMessageBox.warning
QMessageBox.warning = lambda *_args: validation_messages.append(_args[2])
leave_form = FormDialog("Tạo đơn nghỉ phép", [
    Field("start_date", "Từ ngày", "date", "2026-11-23"),
    Field("end_date", "Đến ngày", "date", "2026-11-23"),
    Field("reason", "Lý do", "multiline", "Bận"),
])
leave_form.accept()
assert validation_messages[-1] == "Lý do cần có từ 5 đến 2.000 ký tự."
leave_form.widgets["reason"].setPlainText("Việc gia đình cần giải quyết")
leave_form.widgets["end_date"].setDate(
    __import__("PySide6.QtCore", fromlist=["QDate"]).QDate(2027, 12, 1)
)
leave_form.accept()
assert validation_messages[-1] == "Một đơn xin nghỉ phép tối đa 367 ngày."
leave_form.widgets["end_date"].setDate(
    __import__("PySide6.QtCore", fromlist=["QDate"]).QDate(2026, 11, 24)
)
leave_form.accept()
assert leave_form.result() == FormDialog.Accepted
QMessageBox.warning = original_warning
leave_form.close()
date_input = date_range.widgets["start_date"]
assert date_input.calendarWidget().isGridVisible()
assert date_input.property("calendarPicker") is True
date_range.show()
app.processEvents()
date_snapshot = QPixmap(date_input.size())
date_input.render(date_snapshot)
assert date_snapshot.toImage().pixelColor(
    date_input.width() - 18, date_input.height() // 2
) == QColor("#4F46E5")
QTest.mouseClick(
    date_input,
    Qt.LeftButton,
    pos=__import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(
        date_input.width() - 10, date_input.height() // 2
    ),
)
app.processEvents()
assert date_input.calendarWidget().isVisible()
date_input.calendarWidget().hide()
date_range.close()
adjustment_time = FormDialog("Thời gian điều chỉnh", [
    Field(
        "proposed_check_in",
        "Giờ vào đề xuất",
        "datetime",
        "2026-11-25T08:30:00+07:00",
    ),
])
assert adjustment_time.widgets["proposed_check_in"].displayFormat() == "dd/MM/yyyy HH:mm"
assert adjustment_time.values()["proposed_check_in"].startswith("2026-11-25T08:30")
adjustment_time.close()
admin_window = MainWindow(DummyApi(), admin_only=True)
admin_shift_page = admin_window.stack.widget(
    ADMIN_PAGES.index("Phân ca")
)
date_filter_edits = [
    widget
    for widget in admin_shift_page.findChildren(
        __import__("PySide6.QtWidgets", fromlist=["QDateEdit"]).QDateEdit
    )
    if widget.property("calendarPicker")
]
assert len(date_filter_edits) == 2
assert all(date_edit.calendarPopup() for date_edit in date_filter_edits)
for date_edit in admin_shift_page.findChildren(
    __import__("PySide6.QtWidgets", fromlist=["QDateEdit"]).QDateEdit
):
    assert date_edit.calendarPopup()
    assert date_edit.calendarWidget().isGridVisible()
    assert date_edit.width() >= 150
assert admin_window.stack.count() == len(ADMIN_PAGES)
assert "Phê duyệt thiết bị" in ADMIN_PAGES
assert "Lương & chuyên cần" in ADMIN_PAGES
assert "Thiết bị" not in ADMIN_PAGES
assert ADMIN_PAGES.index("Quản lý chấm công") < ADMIN_PAGES.index("Duyệt nghỉ phép")
assert ADMIN_PAGES.index("Duyệt nghỉ phép") < ADMIN_PAGES.index("Quản lý nhân viên")
assert ADMIN_PAGES.index("Quản lý nhân viên") < ADMIN_PAGES.index("Xác minh ngẫu nhiên")
assert ADMIN_PAGES.index("Xác minh ngẫu nhiên") < ADMIN_PAGES.index("Lương & chuyên cần")
assert ADMIN_PAGES.index("Lương & chuyên cần") < ADMIN_PAGES.index("Cấu hình hệ thống")
admin_sections = {
    label.text() for label in admin_window.findChildren(QLabel, "navSection")
}
assert {
    "TỔNG QUAN",
    "CHẤM CÔNG & CA LÀM",
    "NGHỈ PHÉP",
    "NHÂN SỰ & THIẾT BỊ",
    "GIÁM SÁT & AN NINH",
    "LƯƠNG & BÁO CÁO",
    "HỆ THỐNG",
} <= admin_sections
assert "Trung tâm quản trị" in admin_window.windowTitle()
assert hasattr(admin_window, "admin_metrics")
attendance_columns = next(
    columns
    for page, columns in TABLE_COLUMNS.items()
    if "check_in_at" in columns and "employee_code" in columns
)
assert "check_in_latitude" in attendance_columns
assert "check_out_longitude" in attendance_columns

# Sorting must not detach the visual row from the record used by edit/delete actions.
sorted_table = QTableWidget()
sorted_table.setProperty("page_name", "Quản lý nhân viên")
admin_window.configure_table(sorted_table)
admin_window.table_rows[sorted_table] = []
admin_window.table_filters[sorted_table] = {}
sort_rows = [
    {"id": 1, "employee_code": "A", "full_name": "Dòng một"},
    {"id": 2, "employee_code": "Z", "full_name": "Dòng hai"},
]
original_request = admin_window.api.request
admin_window.api.request = lambda *args, **kwargs: sort_rows
admin_window.load_table(sorted_table, "/api/v1/employees")
sorted_table.sortItems(0, Qt.DescendingOrder)
sorted_table.selectRow(0)
assert sorted_table.item(0, 0).text() == "2"
assert admin_window.selected(sorted_table)["id"] == 2
admin_window.api.request = original_request
assert "check_in_ip" in attendance_columns
assert "check_in_location_source" in attendance_columns
assert "qlineargradient" in admin_window.styleSheet()
assert "QTableWidget::item:selected" in admin_window.styleSheet()
admin_window.toggle_theme()
assert admin_window.dark is True
assert 'QDateEdit[calendarPicker="true"]' in admin_window.styleSheet()
assert "QCalendarWidget QAbstractItemView" in admin_window.styleSheet()
admin_window.toggle_theme()
assert admin_window.dark is False
admin_window.show_page(1)
app.processEvents()
assert admin_window.stack.currentIndex() == 1
admin_labels = {button.text() for button in admin_window.findChildren(QPushButton)}
assert {
    "Thêm",
    "Sửa",
    "Xóa",
    "Xuất Excel",
    "Sao lưu",
    "Khôi phục",
    "Gửi Random Check",
    "Xuất Excel",
    "Làm mới",
    "Cập nhật mức lương",
} <= admin_labels
assert "Xuất CSV" not in admin_labels
assert "Xuất file" not in admin_labels
assert "Reset" not in admin_labels
admin_employee_page = admin_window.stack.widget(ADMIN_PAGES.index("Quản lý nhân viên"))
admin_random_page = admin_window.stack.widget(ADMIN_PAGES.index("Xác minh ngẫu nhiên"))
admin_employee_actions = {
    button.text() for button in admin_employee_page.findChildren(QPushButton)
}
admin_random_actions = {
    button.text() for button in admin_random_page.findChildren(QPushButton)
}
assert "Gửi Random Check" not in admin_employee_actions
assert {"Gửi Random Check", "Xóa"} <= admin_random_actions

# Random Check must select an active employee even when the verification table is empty.
random_table = next(
    table
    for table in admin_random_page.findChildren(QTableWidget)
    if table.property("page_name") == "Xác minh ngẫu nhiên"
)
original_dialog_exec = FormDialog.exec
original_dialog_values = FormDialog.values
original_question = QMessageBox.question
original_information = QMessageBox.information
FormDialog.exec = lambda self: FormDialog.Accepted
FormDialog.values = lambda self: {"employee_id": 7}
QMessageBox.question = lambda *args, **kwargs: QMessageBox.Yes
QMessageBox.information = lambda *args, **kwargs: QMessageBox.Ok
admin_window.trigger_random_check(random_table)
FormDialog.exec = original_dialog_exec
FormDialog.values = original_dialog_values
QMessageBox.question = original_question
QMessageBox.information = original_information
assert any(
    method == "POST" and path == "/api/v1/random-checks/7"
    for method, path, _ in admin_window.api.calls
)
department_table = next(table for table in admin_window.findChildren(QTableWidget) if table.property("page_name") == "Phòng ban")
admin_window.load_table(department_table, "/api/v1/departments")
assert department_table.columnCount() >= 5
assert department_table.horizontalHeader().height() >= 40
assert department_table.verticalHeader().defaultSectionSize() >= 40
assert not admin_window.empty_states[department_table].isHidden()
admin_logout_events = []
admin_window.session_ended.connect(lambda logged_out: admin_logout_events.append(logged_out))
admin_window.resize(900, 600)
admin_window.show()
app.processEvents()
for button in admin_window.findChildren(QPushButton):
    assert not button.icon().isNull(), button.text()
    assert button.minimumHeight() >= 40, button.text()
    assert button.minimumWidth() >= button.fontMetrics().horizontalAdvance(button.text()) + 40
admin_nav_scroll = admin_window.findChild(QScrollArea, "navScroll")
assert admin_nav_scroll is not None
assert admin_nav_scroll.verticalScrollBar().maximum() > 0
for page_name in ("Quản lý nhân viên", "Báo cáo"):
    admin_window.show_page(ADMIN_PAGES.index(page_name))
    app.processEvents()
    page = admin_window.stack.currentWidget()
    split_scroll = page.findChild(QScrollArea, "toolbarScroll")
    assert split_scroll is not None
    assert split_scroll.minimumHeight() >= 126
    toolbar = split_scroll.widget()
    assert toolbar.height() <= split_scroll.viewport().height()
    assert split_scroll.verticalScrollBar().maximum() == 0
    toolbar_buttons = toolbar.findChildren(QPushButton)
    assert toolbar_buttons
    for button in toolbar_buttons:
        assert toolbar.rect().contains(button.geometry()), (page_name, button.text())
    if page_name == "Báo cáo":
        report_labels = [button.text() for button in toolbar_buttons]
        assert report_labels.count("Xuất Excel") == 1
        assert report_labels.count("Xuất PDF") == 1
toolbar_scroll = admin_window.stack.currentWidget().findChild(QScrollArea, "toolbarScroll")
assert toolbar_scroll is not None
assert toolbar_scroll.geometry().right() <= toolbar_scroll.parentWidget().contentsRect().right()
assert toolbar_scroll.horizontalScrollBar().maximum() > 0
admin_window.logout()
assert admin_logout_events == [True]
assert not admin_window.isVisible()
class ManagerApi(DummyApi):
    role = "MANAGER"
manager_user_window = MainWindow(ManagerApi())
manager_admin_window = MainWindow(ManagerApi(), admin_only=True)
assert manager_user_window.page_names == EMPLOYEE_PAGES
assert manager_admin_window.page_names == MANAGER_PAGES
assert MANAGER_PAGES.index("Quản lý chấm công") < MANAGER_PAGES.index("Duyệt nghỉ phép")
assert MANAGER_PAGES.index("Duyệt nghỉ phép") < MANAGER_PAGES.index("Quản lý nhân viên")
assert MANAGER_PAGES.index("Quản lý nhân viên") < MANAGER_PAGES.index("Xác minh ngẫu nhiên")
assert MANAGER_PAGES.index("Xác minh ngẫu nhiên") < MANAGER_PAGES.index("Lương & chuyên cần")
manager_admin_labels = {button.text() for button in manager_admin_window.findChildren(QPushButton)}
assert "Xóa" not in manager_admin_labels
assert "Phê duyệt thiết bị" in MANAGER_PAGES
assert "Lương & chuyên cần" in MANAGER_PAGES
assert {"Phê duyệt", "Thu hồi", "Xóa thiết bị cũ", "Xuất Excel", "Làm mới"} <= manager_admin_labels
manager_employee_page = manager_admin_window.stack.widget(
    MANAGER_PAGES.index("Quản lý nhân viên")
)
manager_random_page = manager_admin_window.stack.widget(
    MANAGER_PAGES.index("Xác minh ngẫu nhiên")
)
assert "Gửi Random Check" not in {
    button.text() for button in manager_employee_page.findChildren(QPushButton)
}
manager_random_actions = {
    button.text() for button in manager_random_page.findChildren(QPushButton)
}
assert "Gửi Random Check" in manager_random_actions
assert "Xóa" not in manager_random_actions
server_stop_events = []
manager_admin_window.session_ended.connect(
    lambda logged_out: server_stop_events.append(logged_out)
)
manager_admin_window.connection_state(True)
manager_admin_window.connection_state(False)
manager_admin_window._close_after_local_server_loss(
    manager_admin_window._local_server_shutdown_generation
)
assert server_stop_events == [False]
manager_user_window.close()
logout_events = []
window.session_ended.connect(lambda logged_out: logout_events.append(logged_out))
window.show()
app.processEvents()
window.logout()
assert logout_events == [True]
assert not window.isVisible()
print("UI_SMOKE_OK")
"""
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = str(root / "client")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "UI_SMOKE_OK" in result.stdout


def test_manager_logout_reopens_login_instead_of_quitting():
    root = Path(__file__).resolve().parents[1]
    script = r"""
from PySide6.QtCore import QTimer
from app import main as app_main

login_count = {"value": 0}

class DummyApi:
    role = None
    employee_id = None
    token = None
    def __init__(self, _config_path):
        pass
    def close(self):
        pass

class DummyLogin:
    Accepted = 1
    def __init__(self, api, admin_only=False):
        self.api = api
        self.admin_only = admin_only
    def show(self):
        pass
    def raise_(self):
        pass
    def activateWindow(self):
        pass
    def exec(self):
        login_count["value"] += 1
        if login_count["value"] == 1:
            self.api.role = "MANAGER"
            return self.Accepted
        return 0
    def deleteLater(self):
        pass

class DummySignal:
    def connect(self, callback):
        self.callback = callback
    def emit(self, value):
        self.callback(value)

class DummyWindow:
    def __init__(self, api, admin_only=False):
        assert api.role == "MANAGER"
        assert admin_only is True
        self.session_ended = DummySignal()
    def show(self):
        QTimer.singleShot(0, lambda: self.session_ended.emit(True))
    def deleteLater(self):
        pass

app_main.SocketClient = DummyApi
app_main.LoginDialog = DummyLogin
app_main.MainWindow = DummyWindow
result = app_main.main(admin_only=True)
assert result == 0
assert login_count["value"] == 2
print("MANAGER_LOGOUT_RELOGIN_OK")
"""
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = str(root / "client")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "MANAGER_LOGOUT_RELOGIN_OK" in result.stdout
