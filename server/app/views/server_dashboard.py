import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.controllers.server_controller import (
    ServerController,
    format_socket_address,
    lan_addresses,
)
from app.core.config import get_settings
from app.services.server_monitor import ServerMonitor, server_monitor


class ServerWindow(QMainWindow):
    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        monitor: ServerMonitor = server_monitor,
        auto_start: bool = True,
    ):
        super().__init__()
        settings = get_settings()
        self.host = host or settings.server_host
        self.port = int(port if port is not None else settings.server_port)
        self.monitor = monitor
        self.controller = ServerController(self.host, self.port, monitor)
        self._last_sequence = 0
        self._last_clients = None
        self._last_error_notification = None
        self.setWindowTitle("Attendance Server — Quản lý TCP LAN")
        self.setMinimumSize(1180, 760)
        self.resize(1450, 900)
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(400)
        if auto_start:
            QTimer.singleShot(150, self._start_server)

    def _build_ui(self):
        self.setStyleSheet(
            """
            QMainWindow, QWidget#page { background: #f3f6fb; color: #17243b; }
            QWidget { color: #17243b; font-family: "Segoe UI"; font-size: 10pt; }
            QLabel#title { font-size: 22pt; font-weight: 700; color: #12213a; }
            QLabel#subtitle { color: #60708a; }
            QFrame#card { background: white; border: 1px solid #dfe6f0; border-radius: 12px; }
            QLabel#card_title { color: #687992; font-size: 9pt; font-weight: 600; }
            QLabel#card_value { color: #132540; font-size: 15pt; font-weight: 700; }
            QLabel#status { border-radius: 12px; padding: 8px 14px; font-weight: 700; }
            QPushButton { border: 0; border-radius: 8px; padding: 10px 16px; font-weight: 600; }
            QPushButton#start { color: white; background: #16835d; }
            QPushButton#start:hover { background: #106b4b; }
            QPushButton#stop { color: white; background: #bd4250; }
            QPushButton#stop:hover { background: #a73240; }
            QPushButton#export { color: #18395f; background: #dce9f8; }
            QPushButton#export:hover { background: #c9dcf2; }
            QLabel#section { font-size: 12pt; font-weight: 700; color: #243650; }
            QTableWidget { background: white; alternate-background-color: #f7f9fc;
                           color: #17243b;
                           border: 1px solid #dfe6f0; border-radius: 8px;
                           gridline-color: #e8edf4; selection-background-color: #dceafb; }
            QTableWidget::item { color: #17243b; }
            QTableWidget::item:selected { color: #17243b; background: #dceafb; }
            QHeaderView::section { background: #eaf0f7; color: #425570; border: 0;
                                   padding: 8px; font-weight: 700; }
            QStatusBar { background: white; color: #60708a; }
            """
        )
        page = QWidget()
        page.setObjectName("page")
        self.setCentralWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(14)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("Attendance Server")
        title.setObjectName("title")
        subtitle = QLabel("Bảng điều khiển TCP Socket — Mạng LAN")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)
        self.status_label = QLabel("Đã dừng")
        self.status_label.setObjectName("status")
        header.addWidget(self.status_label, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)

        cards = QHBoxLayout()
        self.bind_card_value = self._add_card(cards, "SOCKET ĐANG PHỤC VỤ", "Chưa bật")
        self.ip_card_value = self._add_card(cards, "ĐỊA CHỈ IP LAN CHO CLIENT", "Đang dò địa chỉ…")
        self.client_card_value = self._add_card(cards, "CLIENT ĐANG KẾT NỐI", "0")
        layout.addLayout(cards)

        controls = QHBoxLayout()
        self.start_button = QPushButton("Bật Server")
        self.start_button.setObjectName("start")
        self.start_button.clicked.connect(self._start_server)
        self.stop_button = QPushButton("Tắt Server")
        self.stop_button.setObjectName("stop")
        self.stop_button.clicked.connect(self.controller.stop)
        self.export_button = QPushButton("Xuất nhật ký TXT")
        self.export_button.setObjectName("export")
        self.export_button.clicked.connect(self.export_logs)
        controls.addWidget(self.start_button)
        controls.addWidget(self.stop_button)
        controls.addStretch(1)
        controls.addWidget(self.export_button)
        layout.addLayout(controls)

        self.error_label = QLabel()
        self.error_label.setStyleSheet(
            "background: #fde2e3; color: #a73240; border-radius: 8px; padding: 9px;"
        )
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self._section_table("Client đang kết nối", self._make_clients_table()))
        splitter.addWidget(self._section_table("Nhật ký gói tin realtime", self._make_logs_table()))
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, stretch=1)
        self.statusBar().showMessage(
            "Bảng hiển thị tối đa 1.000 sự kiện mới nhất; TXT xuất tối đa 5.000 bản ghi."
        )

    def _start_server(self):
        self._last_error_notification = None
        self.controller.start()

    @staticmethod
    def _add_card(layout: QHBoxLayout, title: str, value: str) -> QLabel:
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        title_label = QLabel(title)
        title_label.setObjectName("card_title")
        value_label = QLabel(value)
        value_label.setObjectName("card_value")
        value_label.setWordWrap(True)
        card_layout.addWidget(title_label)
        card_layout.addWidget(value_label)
        layout.addWidget(card, stretch=1)
        return value_label

    @staticmethod
    def _section_table(title_text: str, table: QTableWidget) -> QWidget:
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(7)
        title = QLabel(title_text)
        title.setObjectName("section")
        layout.addWidget(title)
        layout.addWidget(table)
        return section

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _make_clients_table(self) -> QTableWidget:
        self.clients_table = self._make_table(
            ["IP Client", "Port Client", "Tên máy", "Nhân viên / Tài khoản", "Trạng thái", "Kết nối từ", "Lệnh gần nhất"]
        )
        for column, width in enumerate((145, 95, 160, 190, 170, 175, 190)):
            self.clients_table.setColumnWidth(column, width)
        return self.clients_table

    def _make_logs_table(self) -> QTableWidget:
        self.logs_table = self._make_table(
            [
                "Thời gian",
                "IP Client",
                "Port Client",
                "Máy / Nhân viên",
                "Loại gói",
                "Lệnh",
                "Gói tin nhận",
                "Xử lý (ms)",
                "Kết quả trả về",
            ]
        )
        for column, width in enumerate((175, 135, 95, 190, 105, 175, 310, 100, 220)):
            self.logs_table.setColumnWidth(column, width)
        self.logs_table.cellDoubleClicked.connect(self._show_log_details)
        return self.logs_table

    def refresh(self):
        state = self.monitor.server_snapshot()
        states = {
            "starting": ("Đang khởi động", "#fff2cc", "#785600"),
            "running": ("ĐANG HOẠT ĐỘNG", "#d9f3e7", "#176844"),
            "stopping": ("Đang dừng", "#fff2cc", "#785600"),
            "stopped": ("Đã dừng", "#e7edf5", "#52647e"),
            "error": ("LỖI SERVER", "#fde2e3", "#a52d3a"),
        }
        status_text, background, foreground = states.get(
            state["status"],
            ("Trạng thái không xác định", "#fde2e3", "#a52d3a"),
        )
        self.status_label.setText(status_text)
        self.status_label.setStyleSheet(
            f"background: {background}; color: {foreground}; border-radius: 12px; padding: 8px 14px; font-weight: 700;"
        )
        bind_host = state["bind_host"] or self.host
        bound_port = state["port"] or self.port
        address = format_socket_address(bind_host, bound_port)
        if state["status"] == "running":
            socket_text = address
        elif state["status"] == "starting":
            socket_text = f"Đang mở · {address}"
        elif state["status"] == "stopping":
            socket_text = f"Đang dừng · {address}"
        elif state["status"] == "error":
            socket_text = f"Lỗi · {address}"
        else:
            socket_text = f"Chưa bật · {address}"
        self.bind_card_value.setText(socket_text)
        clients = self.monitor.clients_snapshot()
        self.client_card_value.setText(str(len(clients)))
        bound_port = state["port"] or self.port
        if not state["addresses"] or any(
            not address.endswith(f":{bound_port}") for address in state["addresses"]
        ):
            addresses = lan_addresses(self.host, bound_port)
            self.monitor.set_server_state(
                state["status"],
                state["bind_host"] or self.host,
                bound_port,
                addresses,
                state["error"],
            )
        else:
            addresses = state["addresses"]
        self.ip_card_value.setText("\n".join(addresses) if addresses else "Không tìm thấy IP LAN")
        if state["status"] == "error":
            error = state["error"] or "Không nhận được chi tiết lỗi."
            self.error_label.setText(f"Server gặp lỗi: {error}")
            self.error_label.show()
            if error != self._last_error_notification:
                self._last_error_notification = error
                QMessageBox.critical(
                    self,
                    "TCP Server gặp lỗi",
                    "Server không thể khởi động hoặc đã dừng đột ngột.\n\n"
                    f"Chi tiết: {error}\n\n"
                    "Hãy kiểm tra cấu hình, cổng TCP và cơ sở dữ liệu.",
                )
        else:
            self.error_label.clear()
            self.error_label.hide()
            self._last_error_notification = None
        self.start_button.setEnabled(state["status"] in {"stopped", "error"})
        self.stop_button.setEnabled(state["status"] in {"starting", "running"})
        if state["status"] == "running":
            self.start_button.setEnabled(False)
        if clients != self._last_clients:
            self._render_clients(clients)
            self._last_clients = clients
        for entry in self.monitor.logs_after(self._last_sequence):
            self._append_log(entry)
            self._last_sequence = entry["sequence"]

    def _render_clients(self, clients: list[dict]):
        self.clients_table.setRowCount(len(clients))
        for row, client in enumerate(clients):
            values = (
                client["ip"],
                str(client["port"]),
                client["machine"],
                client["employee"],
                client["status"],
                client["connected_at"],
                client["last_command"],
            )
            for column, value in enumerate(values):
                self._set_item(self.clients_table, row, column, str(value))

    def _append_log(self, entry: dict):
        row = self.logs_table.rowCount()
        self.logs_table.insertRow(row)
        identity = " / ".join(
            value for value in (entry["machine"], entry["employee"]) if value and value != "—"
        )
        duration = (
            f"{entry['duration_ms']:.1f}"
            if entry["duration_ms"] is not None
            else "—"
        )
        result_code = entry["result_code"]
        if result_code is None:
            result = entry["response"]
        elif result_code == 0:
            result = entry["response"]
        else:
            result = f"{result_code} — {entry['response']}"
        values = (
            entry["timestamp"],
            entry["client_ip"],
            str(entry["client_port"]),
            identity,
            entry["packet_type"],
            entry["command"],
            entry["received"],
            duration,
            result,
        )
        for column, value in enumerate(values):
            item = self._set_item(self.logs_table, row, column, str(value))
            item.setData(Qt.ItemDataRole.UserRole, entry)
        while self.logs_table.rowCount() > 1000:
            self.logs_table.removeRow(0)
        self.logs_table.scrollToBottom()

    @staticmethod
    def _set_item(table: QTableWidget, row: int, column: int, text: str):
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        table.setItem(row, column, item)
        return item

    def _show_log_details(self, row: int, _column: int):
        item = self.logs_table.item(row, 0)
        entry = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not entry:
            return
        details = "\n".join(
            (
                f"Thời gian: {entry['timestamp']}",
                f"IP Client: {entry['client_ip']}",
                f"Port Client: {entry['client_port']}",
                f"Máy: {entry['machine']}",
                f"Nhân viên/tài khoản: {entry['employee']}",
                f"Loại gói: {entry['packet_type']}",
                f"Lệnh: {entry['command']}",
                f"Thời gian xử lý: {entry['duration_ms'] if entry['duration_ms'] is not None else '—'} ms",
                f"Mã kết quả: {entry['result_code'] if entry['result_code'] is not None else '—'}",
                f"Gói tin nhận: {entry['received']}",
                f"Kết quả trả về: {entry['response']}",
            )
        )
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setWindowTitle("Chi tiết nhật ký gói tin")
        dialog.setText(details)
        dialog.setStyleSheet(
            """
            QMessageBox { background-color: #ffffff; color: #000000; }
            QMessageBox QLabel { background-color: #ffffff; color: #000000; }
            QMessageBox QPushButton {
                background-color: #f0f0f0;
                color: #000000;
                border: 1px solid #b8b8b8;
                padding: 6px 14px;
            }
            """
        )
        dialog.exec()

    def export_logs(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Xuất nhật ký server",
            str(Path.home() / "attendance-server-log.txt"),
            "Tệp văn bản (*.txt)",
        )
        if not filename:
            return
        if not filename.lower().endswith(".txt"):
            filename += ".txt"
        try:
            entries = self.monitor.logs_snapshot()
            labels = (
                ("timestamp", "Thời gian"),
                ("client_ip", "IP Client"),
                ("client_port", "Port Client"),
                ("machine", "Tên máy"),
                ("employee", "Nhân viên / Tài khoản"),
                ("packet_type", "Loại gói"),
                ("command", "Lệnh"),
                ("received", "Gói tin nhận"),
                ("duration_ms", "Thời gian xử lý (ms)"),
                ("result_code", "Mã kết quả"),
                ("response", "Kết quả trả về"),
            )
            lines = [
                "NHẬT KÝ SERVER — LAN ATTENDANCE",
                f"Tổng số bản ghi: {len(entries)}",
                "",
            ]
            for index, entry in enumerate(entries, start=1):
                lines.append(f"{'=' * 72}\nBẢN GHI {index}")
                for key, label in labels:
                    value = entry.get(key)
                    lines.append(f"{label}: {value if value is not None else '—'}")
                lines.append("")
            with open(filename, "w", newline="", encoding="utf-8-sig") as file:
                file.write("\n".join(lines))
        except OSError as exc:
            QMessageBox.critical(self, "Không thể xuất nhật ký", str(exc))
            return
        self.statusBar().showMessage(f"Đã xuất {len(entries)} bản ghi: {filename}", 7000)

    def closeEvent(self, event):
        self.controller.stop()
        self.controller.wait()
        event.accept()


def launch_server_gui(host: str | None = None, port: int | None = None) -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    window = ServerWindow(host=host, port=port)
    window.show()
    return application.exec()
