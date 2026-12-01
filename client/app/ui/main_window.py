"""Main Desktop Window assembling Client MVC Views, Models, and Controllers."""

from PySide6.QtCore import (
    QDate,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.controllers import (
    AttendanceControllerMixin,
    LeaveControllerMixin,
    OrganizationControllerMixin,
    ReportingPayrollControllerMixin,
    SecurityAdminControllerMixin,
)
from app.models.client_state import (
    ADMIN_PAGES,
    COLUMN_LABELS,
    EMPLOYEE_PAGES,
    MANAGEMENT_NAV_SECTIONS,
    MANAGER_PAGES,
    PAGE_DESCRIPTIONS,
    STATUS_TEXT,
    TABLE_COLUMNS,
    empty_message_for_page,
    endpoint_for_page,
    format_cell_value,
)
from app.network.api import ApiError
from app.network.realtime import RealtimeThread
from app.ui.dialogs import FormDialog
from app.ui.icons import decorate_button
from app.ui.style import ADMIN_DARK, ADMIN_LIGHT, DARK, LIGHT
from app.views.dashboard_view import DashboardViewMixin


class MainWindow(
    DashboardViewMixin,
    AttendanceControllerMixin,
    LeaveControllerMixin,
    OrganizationControllerMixin,
    SecurityAdminControllerMixin,
    ReportingPayrollControllerMixin,
    QMainWindow,
):
    session_ended = Signal(bool)

    def apply_control_design(self) -> None:
        for button in self.findChildren(QPushButton):
            navigation = bool(button.property("nav"))
            decorate_button(button, navigation=navigation)
            if button.property("attendanceAction"):
                button.setMinimumHeight(58)
                button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for scroller in self.findChildren(QScrollArea, "toolbarScroll"):
            content = scroller.widget()
            if content and content.layout():
                content.layout().activate()
                hint = content.sizeHint()
                content.resize(QSize(max(1, hint.width()), max(1, hint.height())))
        for scroller in self.findChildren(QScrollArea, "pageScroll"):
            content = scroller.widget()
            if content and content.layout():
                content.layout().activate()
                content.setMinimumHeight(content.sizeHint().height())

    def __init__(self, api, admin_only=False):
        super().__init__()
        self.api = api
        self.admin_only = admin_only
        self.employee_portal = not admin_only
        self.dark = False
        self.table_rows = {}
        self.table_filters = {}
        self.empty_states = {}
        self.loading_bars = {}
        self.table_pagination = {}
        self.nav_buttons = []
        self._logout_requested = False
        self._session_end_emitted = False
        self._dashboard_error_shown = False
        self._realtime_error_shown = False
        self._realtime_ever_connected = False
        self._local_server_shutdown_generation = 0
        self.setWindowTitle(
            "LAN Attendance — Trung tâm quản trị"
            if admin_only
            else "LAN Attendance — Cổng nhân viên"
        )
        self.setMinimumSize(900, 600)
        self.resize(1360, 820)
        shell = QWidget(objectName="appShell")
        sidebar = QFrame(objectName="adminSidebar" if admin_only else "sidebar")
        root, sidebar_box = QHBoxLayout(shell), QVBoxLayout(sidebar)
        root.setContentsMargins(14, 14, 14, 14)
        sidebar.setFixedWidth(260 if admin_only else 230)
        sidebar_box.setContentsMargins(16, 20, 10, 16)
        sidebar_box.setSpacing(10)
        brand = QLabel("ADMIN\nCONTROL CENTER" if admin_only else "LAN\nATTENDANCE")
        brand.setStyleSheet("font-size: 17pt; font-weight: 800; letter-spacing: 1px;")
        sidebar_box.addWidget(brand)
        if self.employee_portal:
            role_text = "CHẾ ĐỘ NHÂN VIÊN"
        elif api.role == "ADMIN":
            role_text = "QUẢN TRỊ HỆ THỐNG"
        else:
            role_text = "QUẢN LÝ PHÒNG BAN"
        role = QLabel(role_text)
        role.setObjectName("roleBadge")
        role.setAlignment(Qt.AlignCenter)
        sidebar_box.addWidget(role)

        self.nav_scroll = QScrollArea(objectName="navScroll")
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.nav_scroll.setFrameShape(QFrame.NoFrame)
        nav_content = QWidget(objectName="navContent")
        nav = QVBoxLayout(nav_content)
        nav.setContentsMargins(0, 4, 5, 4)
        nav.setSpacing(5)
        self.stack = QStackedWidget()
        management_pages = ADMIN_PAGES if api.role == "ADMIN" else MANAGER_PAGES
        self.page_names = management_pages if admin_only else EMPLOYEE_PAGES
        for name in self.page_names:
            if admin_only and name in MANAGEMENT_NAV_SECTIONS:
                section = QLabel(MANAGEMENT_NAV_SECTIONS[name], objectName="navSection")
                section.setProperty("nav_section", True)
                nav.addWidget(section)
            button, index = QPushButton(name), self.stack.count()
            button.setProperty("nav", True)
            button.setProperty("page_name", name)
            button.setCheckable(True)
            button.setMinimumHeight(40)
            button.clicked.connect(lambda _checked=False, i=index: self.show_page(i))
            nav.addWidget(button)
            self.nav_buttons.append(button)
            self.stack.addWidget(self.make_page(name))
        nav.addStretch()
        self.nav_scroll.setWidget(nav_content)
        sidebar_box.addWidget(self.nav_scroll, 1)

        footer = QFrame(objectName="sidebarFooter")
        footer_box = QVBoxLayout(footer)
        footer_box.setContentsMargins(0, 8, 6, 0)
        footer_box.setSpacing(7)
        theme = QPushButton("Sáng / Tối")
        theme.setProperty("secondary", True)
        theme.clicked.connect(self.toggle_theme)
        footer_box.addWidget(theme)
        logout = QPushButton("Đăng xuất")
        logout.setProperty("danger", True)
        logout.clicked.connect(self.logout)
        footer_box.addWidget(logout)
        self.connection = QLabel("● Đang kết nối")
        self.connection.setWordWrap(True)
        footer_box.addWidget(self.connection)
        sidebar_box.addWidget(footer)
        root.addWidget(sidebar)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(shell)
        self.setStyleSheet(ADMIN_LIGHT if admin_only else LIGHT)
        self.apply_control_design()
        required_sidebar_width = max(
            (button.minimumWidth() for button in self.nav_buttons),
            default=sidebar.width(),
        ) + 34
        sidebar.setFixedWidth(max(sidebar.width(), min(370, required_sidebar_width)))
        if self.nav_buttons:
            self.nav_buttons[0].setChecked(True)
        self.realtime = RealtimeThread(
            lambda: self.api.websocket_url,
            self,
            headers_factory=lambda: self.api.websocket_headers,
        )
        self.realtime.connection_changed.connect(self.connection_state)
        self.realtime.error.connect(self.realtime_error)
        self.realtime.message.connect(self.realtime_message)
        self.realtime.start()
        QTimer.singleShot(50, self.refresh_dashboard)
        if api.device_registration_pending:
            QTimer.singleShot(
                200,
                lambda: QMessageBox.information(
                    self,
                    "Thiết bị mới",
                    "Máy này đã được đăng ký nhưng chưa được phê duyệt.\n\n"
                    "Hãy mở AttendanceAdmin → Phê duyệt thiết bị → chọn máy này → Phê duyệt, "
                    "sau đó chấm công lại.",
                ),
            )

    def make_page(self, name):
        page, layout = QWidget(), QVBoxLayout()
        page.setLayout(layout)
        layout.setContentsMargins(26, 18, 26, 18)
        header, header_box = QFrame(objectName="pageHeader"), QVBoxLayout()
        header.setLayout(header_box)
        header_box.setContentsMargins(20, 14, 20, 14)
        header_box.addWidget(QLabel(name, objectName="title"))
        subtitle = QLabel(PAGE_DESCRIPTIONS.get(name, ""), objectName="subtitle")
        subtitle.setWordWrap(True)
        header_box.addWidget(subtitle)
        self.add_shadow(header, blur=22, y_offset=4, alpha=26)
        layout.addWidget(header)
        if name == "Trung tâm điều hành":
            self.build_admin_dashboard(layout)
            return self.vertical_page_scroller(page)
        if name == "Lương & chuyên cần":
            self.build_payroll_page(layout)
            return self.vertical_page_scroller(page)
        if name == "Tổng quan":
            return self.build_employee_overview_page(page, layout)
        if name == "Chấm công":
            return self.build_attendance_portal_page(page, layout)
        return self.build_table_page(name, page, layout)

    def safe_get(self, path, **kwargs):
        try:
            data = self.api.request("GET", path, **kwargs)
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data["items"]
            return data if isinstance(data, list) else []
        except ApiError as exc:
            QMessageBox.warning(self, "Không tải được dữ liệu liên quan", str(exc))
            return []

    def change_table_page(self, table, endpoint, direction):
        state = self.table_pagination.get(table)
        if not state:
            return
        target = state["page"] + direction
        if 1 <= target <= state["pages"]:
            state["page"] = target
            self.load_table(table, endpoint)

    def apply_table_filters(self, table, endpoint):
        state = self.table_pagination.get(table)
        if state:
            state["page"] = 1
        self.load_table(table, endpoint)

    def refresh_table(self, table, endpoint):
        for key, widget in self.table_filters.get(table, {}).items():
            if isinstance(widget, QLineEdit):
                widget.clear()
            elif isinstance(widget, QComboBox):
                widget.setCurrentIndex(0)
            elif isinstance(widget, QDateEdit):
                widget.setDate(
                    QDate.currentDate().addMonths(-1) if key == "start" else QDate.currentDate()
                )
        state = self.table_pagination.get(table)
        if state:
            state["page"] = 1
        table.clearSelection()
        self.load_table(table, endpoint)
        self.show_toast("Đã đặt lại bộ lọc và tải dữ liệu mới nhất.")

    @staticmethod
    def empty_message(name):
        return empty_message_for_page(name)

    @staticmethod
    def endpoint_for(name):
        return endpoint_for_page(name)

    @staticmethod
    def format_cell(value):
        return format_cell_value(value)

    def show_page(self, index):
        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        end_position = page.pos()
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(240)
        fade.setStartValue(0.18)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        slide = QPropertyAnimation(page, b"pos", self)
        slide.setDuration(260)
        slide.setStartValue(end_position + QPoint(0, 14))
        slide.setEndValue(end_position)
        slide.setEasingCurve(QEasingCurve.OutCubic)
        self.page_animation = QParallelAnimationGroup(self)
        self.page_animation.addAnimation(fade)
        self.page_animation.addAnimation(slide)
        self.page_animation.finished.connect(
            lambda current=page, position=end_position: (
                current.move(position),
                current.setGraphicsEffect(None),
            )
        )
        self.page_animation.start()

    def go_to_page(self, name):
        if name in self.page_names:
            self.show_page(self.page_names.index(name))

    def actions_for(self, name, table):
        common = {
            "Quản lý nhân viên": [("Gửi Random Check", lambda: self.trigger_random_check(table))],
            "Lịch sử": [("Yêu cầu điều chỉnh", lambda: self.request_adjustment(table))],
            "Nghỉ phép": [
                ("Tạo đơn", lambda: self.create_leave(table)),
                ("Hủy đơn", lambda: self.cancel_leave(table)),
            ],
            "Thông báo": [("Đánh dấu đã đọc", lambda: self.mark_read(table))],
            "Hồ sơ cá nhân": [("Đổi mật khẩu", self.change_password)],
            "Phân ca": [("Phân ca", lambda: self.assign_shift(table))],
            "Duyệt điều chỉnh": [
                ("Duyệt", lambda: self.review(table, "adjustment", True)),
                ("Từ chối", lambda: self.review(table, "adjustment", False)),
            ],
            "Duyệt làm thêm giờ": [
                ("Duyệt OT", lambda: self.review(table, "overtime", True)),
                ("Từ chối OT", lambda: self.review(table, "overtime", False)),
            ],
            "Duyệt nghỉ phép": [
                ("Duyệt", lambda: self.review(table, "leave", True)),
                ("Từ chối", lambda: self.review(table, "leave", False)),
            ],
            "Cảnh báo": [
                ("Xác nhận", lambda: self.review(table, "alert", True)),
                ("Bỏ cảnh báo", lambda: self.review(table, "alert", False)),
            ],
            "Phê duyệt thiết bị": [
                ("Phê duyệt", lambda: self.approve_device(table, True)),
                ("Thu hồi", lambda: self.approve_device(table, False)),
                ("Xóa thiết bị cũ", lambda: self.remove_device(table)),
            ],
            "Báo cáo": [
                ("Xuất Excel", lambda: self.export_report("xlsx", table)),
                ("Xuất PDF", lambda: self.export_report("pdf", table)),
            ],
        }
        admin = {
            "Quản lý nhân viên": [
                ("Thêm", lambda: self.create_employee(table)),
                ("Sửa", lambda: self.edit_employee(table)),
                ("Ngừng/Kích hoạt", lambda: self.toggle_employee(table)),
                ("Gửi Random Check", lambda: self.trigger_random_check(table)),
                ("Xóa", lambda: self.delete_record(table, "employees")),
            ],
            "Phòng ban": [
                ("Thêm", lambda: self.create_department(table)),
                ("Sửa", lambda: self.edit_department(table)),
                ("Ngừng", lambda: self.deactivate(table, "departments")),
                ("Xóa", lambda: self.delete_record(table, "departments")),
            ],
            "Chức vụ": [
                ("Thêm", lambda: self.create_position(table)),
                ("Sửa", lambda: self.edit_position(table)),
                ("Ngừng", lambda: self.deactivate(table, "positions")),
                ("Xóa", lambda: self.delete_record(table, "positions")),
            ],
            "Ca làm": [
                ("Thêm", lambda: self.create_shift(table)),
                ("Sửa", lambda: self.edit_shift(table)),
                ("Ngừng", lambda: self.deactivate(table, "shifts")),
                ("Xóa", lambda: self.delete_record(table, "shifts")),
            ],
            "Phân ca": [
                ("Phân ca", lambda: self.assign_shift(table)),
                ("Xóa", lambda: self.delete_record(table, "shift-assignments")),
            ],
            "Quản lý chấm công": [
                ("Xóa", lambda: self.delete_record(table, "attendance")),
            ],
            "Duyệt điều chỉnh": [
                ("Duyệt", lambda: self.review(table, "adjustment", True)),
                ("Từ chối", lambda: self.review(table, "adjustment", False)),
                ("Xóa", lambda: self.delete_record(table, "attendance-adjustments")),
            ],
            "Duyệt nghỉ phép": [
                ("Duyệt", lambda: self.review(table, "leave", True)),
                ("Từ chối", lambda: self.review(table, "leave", False)),
                ("Xóa", lambda: self.delete_record(table, "leaves")),
            ],
            "Loại nghỉ phép": [
                ("Thêm", lambda: self.create_leave_type(table)),
                ("Sửa", lambda: self.edit_leave_type(table)),
                ("Ngừng", lambda: self.deactivate(table, "leave-types")),
                ("Xóa", lambda: self.delete_record(table, "leave-types")),
            ],
            "Quỹ phép": [
                ("Cấp/Cập nhật quỹ", lambda: self.set_leave_balance(table)),
                ("Xóa", lambda: self.delete_record(table, "leave-balances")),
            ],
            "Cảnh báo": [
                ("Xác nhận", lambda: self.review(table, "alert", True)),
                ("Bỏ cảnh báo", lambda: self.review(table, "alert", False)),
                ("Xóa", lambda: self.delete_record(table, "security-alerts")),
            ],
            "Xác minh ngẫu nhiên": [
                ("Xóa", lambda: self.delete_record(table, "random-checks")),
            ],
            "Tài khoản": [
                ("Đổi vai trò", lambda: self.change_role(table)),
                ("Mở khóa", lambda: self.unlock_user(table)),
                ("Xóa", lambda: self.delete_record(table, "users")),
            ],
            "Cấu hình hệ thống": [
                ("Cập nhật", lambda: self.update_setting(table)),
                ("Sao lưu", self.create_backup),
                ("Khôi phục", self.restore_backup),
                ("Xóa", lambda: self.delete_record(table, "settings", "key")),
            ],
        }
        if self.api.role == "ADMIN":
            return (common | admin).get(name, [])
        return common.get(name, [])

    def load_table(self, table, endpoint):
        path, _, query = endpoint.partition("?")
        params = dict(part.split("=", 1) for part in query.split("&") if part)
        if self.employee_portal and path in (
            "/api/v1/attendance",
            "/api/v1/shift-assignments",
            "/api/v1/leaves",
        ):
            params["mine"] = True
        for key, widget in self.table_filters.get(table, {}).items():
            if isinstance(widget, QDateEdit):
                value = widget.date().toString("yyyy-MM-dd")
            elif isinstance(widget, QComboBox):
                value = widget.currentData()
            else:
                value = widget.text().strip()
            if value is not None and value != "":
                params[key] = value
            else:
                params.pop(key, None)
        if path == "/api/v1/reports/attendance" and not {"start", "end"} <= params.keys():
            params.update(
                start=QDate.currentDate().addMonths(-1).toString("yyyy-MM-dd"),
                end=QDate.currentDate().toString("yyyy-MM-dd"),
            )
        pagination_state = self.table_pagination.get(table)
        if pagination_state:
            params["page"] = pagination_state["page"]
            params["page_size"] = pagination_state["page_size"]
        loading = self.loading_bars.get(table)
        if loading:
            loading.show()
            QApplication.processEvents()
        try:
            data = self.api.request("GET", path, params=params)
        except ApiError as exc:
            QMessageBox.warning(self, "Không tải được dữ liệu", str(exc))
            return
        finally:
            if loading:
                loading.hide()
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            rows = data["items"]
            metadata = data.get("pagination", {})
            if pagination_state:
                pagination_state.update(
                    page=int(metadata.get("page", 1)),
                    pages=int(metadata.get("pages", 1)),
                    total=int(metadata.get("total", len(rows))),
                )
                pagination_state["label"].setText(
                    f"Trang {pagination_state['page']}/{pagination_state['pages']}"
                    f" — {pagination_state['total']} bản ghi"
                )
                pagination_state["previous"].setEnabled(pagination_state["page"] > 1)
                pagination_state["next"].setEnabled(
                    pagination_state["page"] < pagination_state["pages"]
                )
        elif path == "/api/v1/clients" and isinstance(data, dict):
            rows = [{"user_id": user_id, "connections": 1} for user_id in data.get("user_ids", [])]
        else:
            rows = data if isinstance(data, list) else [data]
        rows = [row for row in rows if isinstance(row, dict)]
        self.table_rows[table] = rows
        page_name = table.property("page_name")
        columns = list(TABLE_COLUMNS.get(page_name, []))
        if not columns:
            for row in rows:
                for key in row:
                    if key not in columns:
                        columns.append(key)
        table.setSortingEnabled(False)
        table.clearContents()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels([COLUMN_LABELS.get(key, key) for key in columns])
        table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            for col_idx, key in enumerate(columns):
                value = row.get(key, "")
                if key in (
                    "check_in_latitude",
                    "check_in_longitude",
                    "check_out_latitude",
                    "check_out_longitude",
                ) and value not in (None, ""):
                    text = f"{float(value):.6f}"
                else:
                    text = self.format_cell(value)
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, row)
                item.setToolTip(text)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if key in ("status", "result", "role"):
                    self.color_status_item(item, value)
                elif key in ("check_in_latitude", "check_out_latitude") and value is not None:
                    item.setForeground(QBrush(QColor("#075985")))
                    item.setBackground(QBrush(QColor("#E0F2FE")))
                elif key in ("check_in_longitude", "check_out_longitude") and value is not None:
                    item.setForeground(QBrush(QColor("#166534")))
                    item.setBackground(QBrush(QColor("#DCFCE7")))
                table.setItem(row_idx, col_idx, item)
        table.resizeColumnsToContents()
        if columns:
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            self.fit_table_columns(table, columns)
        table.setSortingEnabled(bool(rows))
        if table in self.empty_states:
            self.empty_states[table].setVisible(not rows)

    def selected(self, table):
        index, rows = table.currentRow(), self.table_rows.get(table, [])
        if index < 0:
            QMessageBox.information(self, "Chọn dữ liệu", "Hãy chọn một dòng trước.")
            return None
        anchor = table.item(index, 0)
        attached_row = anchor.data(Qt.UserRole) if anchor else None
        if isinstance(attached_row, dict):
            return attached_row
        if index >= len(rows):
            QMessageBox.information(self, "Chọn dữ liệu", "Dòng được chọn không còn hợp lệ.")
            return None
        return rows[index]

    def submit_dialog(self, title, fields, method, path):
        dialog = FormDialog(title, fields, self)
        if dialog.exec() != FormDialog.Accepted:
            return None
        try:
            result = self.api.request(method, path, json=dialog.values())
            self.show_toast("Đã lưu thay đổi thành công.")
            return {} if result is None else result
        except ApiError as exc:
            QMessageBox.warning(self, "Không thực hiện được", str(exc))
            return None

    def toggle_theme(self):
        self.dark = not self.dark
        if self.admin_only:
            self.setStyleSheet(ADMIN_DARK if self.dark else ADMIN_LIGHT)
        else:
            self.setStyleSheet(DARK if self.dark else LIGHT)
        if hasattr(self, "payroll_data"):
            self.render_payroll_charts(self.payroll_data)

    def show_toast(self, message, error=False):
        if hasattr(self, "toast") and self.toast:
            self.toast.deleteLater()
        self.toast = QFrame(self.centralWidget())
        self.toast.setStyleSheet(
            "QFrame { background: %s; border-radius: 10px; } "
            "QLabel { color: white; background: transparent; padding: 11px 16px; font-weight: 600; }"
            % ("#B91C1C" if error else ("#0E7490" if self.admin_only else "#166534"))
        )
        box = QHBoxLayout(self.toast)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(QLabel(message))
        self.toast.adjustSize()
        margin = 24
        self.toast.move(
            self.centralWidget().width() - self.toast.width() - margin,
            self.centralWidget().height() - self.toast.height() - margin,
        )
        effect = QGraphicsOpacityEffect(self.toast)
        self.toast.setGraphicsEffect(effect)
        self.toast_animation = QPropertyAnimation(effect, b"opacity", self)
        self.toast_animation.setDuration(180)
        self.toast_animation.setStartValue(0.0)
        self.toast_animation.setEndValue(1.0)
        self.toast.show()
        self.toast.raise_()
        self.toast_animation.start()
        QTimer.singleShot(3200, self.toast.hide)

    def closeEvent(self, event):
        self._finish_session(logged_out=self._logout_requested)
        event.accept()


__all__ = [
    "ADMIN_PAGES",
    "COLUMN_LABELS",
    "EMPLOYEE_PAGES",
    "MANAGEMENT_NAV_SECTIONS",
    "MANAGER_PAGES",
    "MainWindow",
    "PAGE_DESCRIPTIONS",
    "STATUS_TEXT",
    "TABLE_COLUMNS",
]
