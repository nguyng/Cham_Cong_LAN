"""Client MVC View Layer: Dashboard, Attendance Portal, and Table Page widget construction."""

from datetime import datetime

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
)
from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QComboBox,
    QDateEdit,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)


class DashboardViewMixin:
    """Pure UI View construction helpers for dashboards, attendance hero, and table pages."""

    @staticmethod
    def add_shadow(widget, blur=24, y_offset=6, alpha=38):
        shadow = QGraphicsDropShadowEffect(widget)
        shadow.setBlurRadius(blur)
        shadow.setOffset(0, y_offset)
        shadow.setColor(QColor(15, 23, 42, alpha))
        widget.setGraphicsEffect(shadow)

    @staticmethod
    def configure_table(table: QTableWidget) -> None:
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideRight)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        table.setShowGrid(False)
        table.setCornerButtonEnabled(False)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(42)
        header = table.horizontalHeader()
        header.setFixedHeight(44)
        header.setMinimumSectionSize(76)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionsClickable(True)
        header.setHighlightSections(False)

    @staticmethod
    def fit_table_columns(table: QTableWidget, columns: list[str]) -> None:
        compact = {"id", "active", "approved", "paid", "deduct_balance", "year"}
        wide = {
            "full_name",
            "email",
            "reason",
            "description",
            "message",
            "employee",
            "review_note",
        }
        medium = {
            "employee_code",
            "department_name",
            "position_name",
            "status",
            "device_name",
            "username",
            "role",
        }
        coordinates = {
            "check_in_latitude",
            "check_in_longitude",
            "check_out_latitude",
            "check_out_longitude",
        }
        for index, key in enumerate(columns):
            minimum = 72 if key in compact else 185 if key in wide else 135 if key in medium else 112
            if key in coordinates:
                minimum = 128
            table.setColumnWidth(index, min(280, max(minimum, table.columnWidth(index))))
            header_item = table.horizontalHeaderItem(index)
            if header_item:
                header_item.setToolTip(header_item.text())
        table.horizontalHeader().setStretchLastSection(len(columns) <= 5)

    @staticmethod
    def toolbar_scroller(content: QWidget, height: int = 72) -> QScrollArea:
        content_layout = content.layout()
        if content_layout:
            content_layout.setSizeConstraint(QLayout.SetMinimumSize)
        content.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        content.adjustSize()
        scroller = QScrollArea(objectName="toolbarScroll")
        scroller.setSizeAdjustPolicy(QAbstractScrollArea.AdjustIgnored)
        scroller.setWidgetResizable(False)
        scroller.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        scroller.setMinimumWidth(0)
        scroller.setFrameShape(QFrame.NoFrame)
        scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroller.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroller.setMinimumHeight(height)
        scroller.setMaximumHeight(height + 12)
        scroller.setWidget(content)
        return scroller

    @staticmethod
    def vertical_page_scroller(content: QWidget) -> QScrollArea:
        if content.layout():
            content.layout().activate()
        content.setMinimumWidth(0)
        content.setMinimumHeight(content.sizeHint().height())
        scroller = QScrollArea(objectName="pageScroll")
        scroller.setWidgetResizable(True)
        scroller.setFrameShape(QFrame.NoFrame)
        scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroller.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroller.setWidget(content)
        return scroller

    @staticmethod
    def color_status_item(item, value):
        palette = {
            "APPROVED": ("#166534", "#DCFCE7"),
            "VERIFIED": ("#166534", "#DCFCE7"),
            "ON_TIME": ("#166534", "#DCFCE7"),
            "ADMIN": ("#155E75", "#CFFAFE"),
            "PENDING": ("#92400E", "#FEF3C7"),
            "OPEN": ("#92400E", "#FEF3C7"),
            "MANAGER": ("#5B21B6", "#EDE9FE"),
            "REJECTED": ("#991B1B", "#FEE2E2"),
            "MISSED": ("#991B1B", "#FEE2E2"),
            "LATE": ("#991B1B", "#FEE2E2"),
            "EMPLOYEE": ("#1E40AF", "#DBEAFE"),
        }
        if str(value) in palette:
            foreground, background = palette[str(value)]
            item.setForeground(QBrush(QColor(foreground)))
            item.setBackground(QBrush(QColor(background)))

    def build_employee_overview_page(self, page: QWidget, layout: QVBoxLayout) -> QWidget:
        self.metrics, grid = {}, QGridLayout()
        metric_definitions = [
            ("present", "Đang có mặt"),
            ("late", "Đi muộn"),
            ("pending_leave", "Đơn chờ duyệt"),
            ("open_alerts", "Cảnh báo"),
        ]
        tones = ("blue", "violet", "mint", "coral")
        for i, (key, label) in enumerate(metric_definitions):
            card, box = QFrame(objectName="card"), QVBoxLayout()
            card.setProperty("tone", tones[i % len(tones)])
            card.setLayout(box)
            box.addWidget(QLabel(label))
            value = QLabel("—", objectName="metric")
            box.addWidget(value)
            self.metrics[key] = value
            grid.addWidget(card, i // 2, i % 2)
            self.add_shadow(card, blur=20, y_offset=5, alpha=24)
        layout.addLayout(grid)
        self.chart_values = QBarSet("Số lượng")
        self.chart_values.setColor(QColor("#4F46E5"))
        self.chart_values.setBorderColor(QColor("#4338CA"))
        self.chart_values.append([0] * len(metric_definitions))
        series = QBarSeries()
        series.append(self.chart_values)
        chart = QChart()
        chart.addSeries(series)
        chart.createDefaultAxes()
        chart.setTitle("Tình hình trong ngày")
        chart.setTitleFont(QFont("Segoe UI", 12, QFont.DemiBold))
        chart.setAnimationOptions(QChart.SeriesAnimations)
        categories = QBarCategoryAxis()
        categories.append([label for _, label in metric_definitions])
        for axis in chart.axes(Qt.Horizontal):
            chart.removeAxis(axis)
        chart.addAxis(categories, Qt.AlignBottom)
        series.attachAxis(categories)
        chart.legend().setVisible(False)
        chart_view = QChartView(chart)
        chart_view.setRenderHint(QPainter.Antialiasing)
        chart_view.setMinimumHeight(300)
        layout.addWidget(chart_view)
        return page

    def build_attendance_portal_page(self, page: QWidget, layout: QVBoxLayout) -> QScrollArea:
        hero = QFrame(objectName="attendanceHero")
        self.add_shadow(hero, blur=34, y_offset=9, alpha=52)
        hero_box = QVBoxLayout(hero)
        hero_box.setContentsMargins(32, 26, 32, 26)
        hero_box.setSpacing(4)
        eyebrow = QLabel("THỜI GIAN MÁY CHỦ", objectName="attendanceEyebrow")
        eyebrow.setAlignment(Qt.AlignCenter)
        self.attendance_clock = QLabel(objectName="attendanceClock")
        self.attendance_clock.setAlignment(Qt.AlignCenter)
        self.attendance_date = QLabel(objectName="attendanceDate")
        self.attendance_date.setAlignment(Qt.AlignCenter)
        self.attendance_status = QLabel("CHƯA CHECK-IN", objectName="attendanceStatus")
        self.attendance_status.setAlignment(Qt.AlignCenter)
        hero_box.addWidget(eyebrow)
        hero_box.addWidget(self.attendance_clock)
        hero_box.addWidget(self.attendance_date)
        hero_box.addSpacing(10)
        hero_box.addWidget(self.attendance_status, 0, Qt.AlignCenter)
        layout.addWidget(hero)

        action_card = QFrame(objectName="attendanceActionCard")
        self.add_shadow(action_card, blur=22, y_offset=5, alpha=26)
        action_box = QVBoxLayout(action_card)
        action_box.setContentsMargins(24, 20, 24, 20)
        action_box.setSpacing(14)
        action_box.addWidget(QLabel("Ghi nhận thời gian làm việc", objectName="sectionTitle"))
        action_box.addWidget(
            QLabel(
                "Chọn thao tác phù hợp. Thời gian lấy từ Server và vị trí lấy từ GPS của máy.",
                objectName="subtitle",
            )
        )
        gps_panel = QFrame(objectName="attendanceGpsPanel")
        gps_box = QHBoxLayout(gps_panel)
        gps_box.setContentsMargins(16, 12, 16, 12)
        gps_icon = QLabel("⌖", objectName="gpsIcon")
        gps_text = QVBoxLayout()
        gps_text.setSpacing(2)
        gps_text.addWidget(QLabel("VỊ TRÍ CHẤM CÔNG", objectName="gpsTitle"))
        self.attendance_location = QLabel(
            "GPS sẽ được xác định khi bạn nhấn CHECK-IN hoặc CHECK-OUT.",
            objectName="gpsValue",
        )
        self.attendance_location.setWordWrap(True)
        gps_text.addWidget(self.attendance_location)
        gps_box.addWidget(gps_icon)
        gps_box.addLayout(gps_text, 1)
        action_box.addWidget(gps_panel)
        buttons = QVBoxLayout()
        buttons.setSpacing(14)
        self.check_in_button = QPushButton("▶  CHECK-IN")
        self.check_in_button.setProperty("attendanceAction", "checkin")
        self.check_in_button.setMinimumHeight(58)
        self.check_in_button.clicked.connect(
            lambda _checked=False: self.do_attendance("check-in")
        )
        self.check_out_button = QPushButton("■  CHECK-OUT")
        self.check_out_button.setProperty("attendanceAction", "checkout")
        self.check_out_button.setMinimumHeight(58)
        self.check_out_button.clicked.connect(
            lambda _checked=False: self.do_attendance("check-out")
        )
        buttons.addWidget(self.check_in_button)
        buttons.addWidget(self.check_out_button)
        action_box.addLayout(buttons)
        layout.addWidget(action_card)

        summary = QGridLayout()
        summary.setHorizontalSpacing(14)
        self.attendance_summary = {}
        summary_tones = ("violet", "mint", "coral", "blue")
        for column, (key, title, icon) in enumerate(
            (
                ("shift", "Ca làm hôm nay", "◷"),
                ("check_in", "Giờ vào", "→"),
                ("check_out", "Giờ ra", "←"),
                ("worked", "Thời gian làm", "◴"),
            )
        ):
            card = QFrame(objectName="attendanceSummaryCard")
            card.setProperty("tone", summary_tones[column])
            self.add_shadow(card, blur=18, y_offset=4, alpha=22)
            card_box = QVBoxLayout(card)
            card_box.setContentsMargins(18, 16, 18, 16)
            card_box.addWidget(QLabel(f"{icon}  {title}", objectName="summaryTitle"))
            value = QLabel("—", objectName="summaryValue")
            card_box.addWidget(value)
            self.attendance_summary[key] = value
            summary.addWidget(card, 0, column)
        layout.addLayout(summary)

        notice = QFrame(objectName="attendanceNotice")
        notice_box = QHBoxLayout(notice)
        notice_box.setContentsMargins(18, 12, 18, 12)
        notice_icon = QLabel("✓", objectName="noticeIcon")
        self.attendance_notice = QLabel(
            "Thiết bị, kết nối LAN và tọa độ GPS sẽ được xác minh khi chấm công.",
            objectName="noticeText",
        )
        self.attendance_notice.setWordWrap(True)
        notice_box.addWidget(notice_icon)
        notice_box.addWidget(self.attendance_notice, 1)
        layout.addWidget(notice)

        guide = QFrame(objectName="attendanceGuide")
        self.add_shadow(guide, blur=20, y_offset=5, alpha=24)
        guide_box = QVBoxLayout(guide)
        guide_box.setContentsMargins(20, 16, 20, 16)
        guide_box.addWidget(QLabel("Quy trình chấm công an toàn", objectName="sectionTitle"))
        steps = QHBoxLayout()
        steps.setSpacing(12)
        for step_index, (number, title, description) in enumerate(
            (
                ("01", "Kiểm tra ca", "Xác nhận ca làm hôm nay trước khi bắt đầu."),
                ("02", "Xác định GPS", "Cho phép Windows lấy kinh độ, vĩ độ rồi CHECK-IN."),
                ("03", "Kết thúc ca", "CHECK-OUT để lưu thời gian và vị trí rời ca."),
            )
        ):
            step = QFrame(objectName="attendanceStep")
            step.setProperty("tone", ("blue", "mint", "coral")[step_index])
            step_box = QHBoxLayout(step)
            step_box.setContentsMargins(14, 12, 14, 12)
            badge = QLabel(number, objectName="stepNumber")
            text_box = QVBoxLayout()
            text_box.addWidget(QLabel(title, objectName="stepTitle"))
            detail = QLabel(description, objectName="stepText")
            detail.setWordWrap(True)
            text_box.addWidget(detail)
            step_box.addWidget(badge)
            step_box.addLayout(text_box, 1)
            steps.addWidget(step, 1)
        guide_box.addLayout(steps)
        layout.addWidget(guide)
        layout.addStretch()

        def update_clock():
            now = datetime.now()
            self.attendance_clock.setText(now.strftime("%H:%M:%S"))
            self.attendance_date.setText(
                f"{self.vietnamese_weekday(now.weekday())}, {now.strftime('%d/%m/%Y')}"
            )

        timer = QTimer(page)
        timer.timeout.connect(update_clock)
        update_clock()
        timer.start(1000)
        QTimer.singleShot(120, self.refresh_attendance_panel)
        return self.vertical_page_scroller(page)

    def build_admin_dashboard(self, layout: QVBoxLayout) -> None:
        self.admin_metrics = {}
        grid = QGridLayout()
        definitions = [
            ("total_employees", "Nhân viên hoạt động"),
            ("present", "Đang có mặt"),
            ("late", "Đi muộn hôm nay"),
            ("pending_leave", "Đơn phép chờ duyệt"),
            ("open_alerts", "Cảnh báo đang mở"),
            ("connected_clients", "Client trực tuyến"),
        ]
        tones = ("blue", "violet", "mint", "coral", "amber")
        for index, (key, title) in enumerate(definitions):
            card = QFrame(objectName="adminCard")
            card.setProperty("tone", tones[index % len(tones)])
            self.add_shadow(card, blur=20, y_offset=5, alpha=26)
            box = QVBoxLayout(card)
            box.addWidget(QLabel(title))
            value = QLabel("—", objectName="adminMetric")
            box.addWidget(value)
            self.admin_metrics[key] = value
            grid.addWidget(card, index // 3, index % 3)
        layout.addLayout(grid)

        quick_card = QFrame(objectName="card")
        quick_card.setProperty("tone", "violet")
        self.add_shadow(quick_card, blur=22, y_offset=5, alpha=25)
        quick = QVBoxLayout(quick_card)
        quick.addWidget(QLabel("Tác vụ quản trị nhanh", objectName="emptyTitle"))
        quick.addWidget(
            QLabel(
                "Thiết lập danh mục theo thứ tự: Phòng ban → Chức vụ → Ca làm → Nhân viên → Phân ca.",
                objectName="subtitle",
            )
        )
        buttons = QGridLayout()
        buttons.setHorizontalSpacing(10)
        buttons.setVerticalSpacing(10)
        for index, (label, target) in enumerate(
            (
                ("Thêm nhân viên", "Quản lý nhân viên"),
                ("Phân ca", "Phân ca"),
                ("Duyệt nghỉ phép", "Duyệt nghỉ phép"),
                ("Xử lý cảnh báo", "Cảnh báo"),
                ("Xem bảng lương", "Lương & chuyên cần"),
                ("Xem báo cáo", "Báo cáo"),
            )
        ):
            button = QPushButton(label)
            button.clicked.connect(lambda _=False, page_name=target: self.go_to_page(page_name))
            buttons.addWidget(button, index // 2, index % 2)
        quick.addLayout(buttons)
        layout.addWidget(quick_card)
        layout.addStretch()

    def build_table_page(self, name: str, page: QWidget, layout: QVBoxLayout) -> QWidget:
        toolbar, controls = QFrame(objectName="toolbar"), QHBoxLayout()
        toolbar.setLayout(controls)
        controls.setContentsMargins(12, 10, 12, 10)
        controls.setSpacing(8)
        self.add_shadow(toolbar, blur=18, y_offset=4, alpha=20)
        table = QTableWidget()
        table.setProperty("page_name", name)
        self.configure_table(table)
        endpoint = self.endpoint_for(name)
        self.add_page_filters(name, table, controls)
        refresh = QPushButton("↻ Làm mới")
        refresh.setProperty("secondary", True)
        refresh.setToolTip("Đặt lại bộ lọc, phân trang và tải dữ liệu mới nhất")
        refresh.clicked.connect(lambda _=False, t=table, e=endpoint: self.refresh_table(t, e))
        controls.addWidget(refresh)
        if self.admin_only:
            export = QPushButton("⇩ Xuất Excel")
            export.setProperty("secondary", True)
            export.clicked.connect(lambda _=False, t=table: self.export_table_excel(t))
            controls.addWidget(export)
        for label, handler in self.actions_for(name, table):
            button = QPushButton(label)
            if label.startswith("Xóa"):
                button.setProperty("danger", True)
            button.clicked.connect(handler)
            controls.addWidget(button)
        controls.addStretch()
        layout.addWidget(self.toolbar_scroller(toolbar))
        loading = QProgressBar()
        loading.setRange(0, 0)
        loading.setTextVisible(False)
        loading.setFixedHeight(4)
        loading.hide()
        self.loading_bars[table] = loading
        layout.addWidget(loading)
        empty = QFrame(objectName="emptyCard")
        empty_box = QVBoxLayout(empty)
        empty_box.setContentsMargins(22, 18, 22, 18)
        empty_box.addWidget(QLabel("Chưa có dữ liệu", objectName="emptyTitle"))
        empty_text = QLabel(self.empty_message(name), objectName="emptyText")
        empty_text.setWordWrap(True)
        empty_box.addWidget(empty_text)
        empty.hide()
        self.empty_states[table] = empty
        layout.addWidget(empty)
        layout.addWidget(table)
        pagination_bar = QHBoxLayout()
        previous_page = QPushButton("‹ Trang trước")
        previous_page.setProperty("secondary", True)
        page_label = QLabel("Trang 1/1 — 0 bản ghi")
        next_page = QPushButton("Trang sau ›")
        next_page.setProperty("secondary", True)
        previous_page.setEnabled(False)
        next_page.setEnabled(False)
        pagination_bar.addStretch()
        pagination_bar.addWidget(previous_page)
        pagination_bar.addWidget(page_label)
        pagination_bar.addWidget(next_page)
        self.table_pagination[table] = {
            "page": 1,
            "page_size": 50,
            "pages": 1,
            "total": 0,
            "label": page_label,
            "previous": previous_page,
            "next": next_page,
        }
        previous_page.clicked.connect(
            lambda _=False, t=table, e=endpoint: self.change_table_page(t, e, -1)
        )
        next_page.clicked.connect(
            lambda _=False, t=table, e=endpoint: self.change_table_page(t, e, 1)
        )
        layout.addLayout(pagination_bar)
        QTimer.singleShot(100, lambda t=table, e=endpoint: self.load_table(t, e))
        return page

    def add_page_filters(self, name: str, table: QTableWidget, controls: QHBoxLayout) -> None:
        filters = {}
        endpoint = self.endpoint_for(name)
        if name == "Quản lý nhân viên":
            search = QLineEdit()
            search.setPlaceholderText("Tìm mã, tên hoặc email...")
            search.setClearButtonEnabled(True)
            search.returnPressed.connect(lambda t=table, e=endpoint: self.apply_table_filters(t, e))
            controls.addWidget(search)
            filters["search"] = search
            active = QComboBox()
            active.addItem("Tất cả trạng thái", None)
            active.addItem("Đang hoạt động", True)
            active.addItem("Đã ngừng", False)
            controls.addWidget(active)
            filters["active"] = active
            departments = QComboBox()
            departments.addItem("Tất cả phòng ban", None)
            for item in self.safe_get("/api/v1/departments"):
                departments.addItem(item["name"], item["id"])
            controls.addWidget(departments)
            filters["department_id"] = departments
        if name in (
            "Lịch sử",
            "Lịch làm việc",
            "Phân ca",
            "Quản lý chấm công",
            "Báo cáo",
        ):
            start = QDateEdit(calendarPopup=True)
            start.setDisplayFormat("dd/MM/yyyy")
            start.setDate(QDate.currentDate().addMonths(-1))
            end = QDateEdit(calendarPopup=True)
            end.setDisplayFormat("dd/MM/yyyy")
            end.setDate(QDate.currentDate())
            controls.addWidget(QLabel("Từ"))
            controls.addWidget(start)
            controls.addWidget(QLabel("Đến"))
            controls.addWidget(end)
            filters.update({"start": start, "end": end})
        if name in ("Quản lý chấm công", "Báo cáo", "Xác minh ngẫu nhiên"):
            employees = QComboBox()
            employees.addItem("Tất cả nhân viên", None)
            for item in self.safe_get("/api/v1/employees", params={"active": True}):
                employees.addItem(f"{item['employee_code']} — {item['full_name']}", item["id"])
            controls.addWidget(employees)
            filters["employee_id"] = employees
        if name == "Báo cáo" and self.api.role == "ADMIN":
            departments = QComboBox()
            departments.addItem("Tất cả phòng ban", None)
            for item in self.safe_get("/api/v1/departments"):
                departments.addItem(item["name"], item["id"])
            controls.addWidget(departments)
            filters["department_id"] = departments
        if name == "Duyệt điều chỉnh":
            status = QComboBox()
            status.addItem("Đang chờ duyệt", "PENDING")
            status.addItem("Tất cả trạng thái", None)
            status.addItem("Đã duyệt", "APPROVED")
            status.addItem("Đã từ chối", "REJECTED")
            controls.addWidget(status)
            filters["status"] = status
        if name == "Phê duyệt thiết bị":
            approval = QComboBox()
            approval.addItem("Đang chờ phê duyệt", False)
            approval.addItem("Tất cả thiết bị", None)
            approval.addItem("Đã phê duyệt", True)
            controls.addWidget(approval)
            filters["approved"] = approval
        if filters:
            apply_filter = QPushButton("Áp dụng bộ lọc")
            apply_filter.setProperty("secondary", True)
            apply_filter.clicked.connect(
                lambda _=False, t=table, e=endpoint: self.apply_table_filters(t, e)
            )
            controls.addWidget(apply_filter)
        self.table_filters[table] = filters
