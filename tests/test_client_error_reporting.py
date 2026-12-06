import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_client_script(script):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "client")
    environment["QT_QPA_PLATFORM"] = "offscreen"
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_location_error_message_is_preserved_in_attendance_ui():
    script = r"""
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton
from app.ui.attendance_portal import AttendancePortalMixin

app = QApplication([])
class Api:
    config = {"allow_lan_ip_location_fallback": False}

class Window(AttendancePortalMixin):
    def __init__(self):
        self.api = Api()
        self.attendance_location = QLabel()
        self.check_in_button = QPushButton()
        self.check_out_button = QPushButton()
        self._attendance_previous_buttons = (True, False)
        self.finished = None
    def _finish_attendance(self, completed):
        self.finished = completed

window = Window()
message = "Windows không cho phép truy cập vị trí. Hãy bật quyền Location."
with patch("app.ui.attendance_portal.QMessageBox.warning") as warning:
    window._attendance_location_failed(message)
assert window.attendance_location.text() == message
assert warning.call_args.args[2] == message
assert window.finished is False
"""
    result = run_client_script(script)
    assert result.returncode == 0, result.stderr


def test_failed_table_refresh_clears_stale_rows_without_success_toast():
    script = r"""
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QTableWidget
from app.network.socket_client import SocketError
from app.ui.main_window import MainWindow
from app.network.realtime import RealtimeThread

RealtimeThread.start = lambda self: None
class Api:
    role = "EMPLOYEE"
    employee_id = 1
    local_server = False
    device_registration_pending = False
    config = {"server_host": "192.0.2.1", "server_port": 8000}
    token = "test"
    def __init__(self):
        self.fail_requests = False
    def request(self, method, path, **kwargs):
        if self.fail_requests:
            raise SocketError("Server không phản hồi.")
        return []

app = QApplication([])
api = Api()
window = MainWindow(api)
table = next(
    table for table in window.findChildren(QTableWidget)
    if table.property("page_name") == "Lịch sử"
)
table.setColumnCount(1)
table.setRowCount(1)
window.table_rows[table] = [{"id": 99}]
api.fail_requests = True
with (
    patch("app.ui.main_window.QMessageBox.warning"),
    patch.object(window, "show_toast") as toast,
):
    assert window.load_table(table, "/api/v1/attendance") is False
    assert table.rowCount() == 0
    assert window.table_rows[table] == []
    assert toast.call_count == 0
    empty = window.empty_states[table]
    assert not empty.isHidden()
    assert empty.findChild(QLabel, "emptyTitle").text() == "Không tải được dữ liệu"
    window.refresh_table(table, "/api/v1/attendance")
    assert toast.call_count == 0
window.close()
"""
    result = run_client_script(script)
    assert result.returncode == 0, result.stderr


def test_startup_error_dialog_contains_configuration_failure_reason():
    script = r"""
from unittest.mock import patch
from PySide6.QtWidgets import QMessageBox
from app import main as app_main
from app.network.socket_client import SocketError

class BrokenApi:
    def __init__(self, _path):
        raise SocketError("Cấu hình ứng dụng không hợp lệ.")

app_main.SocketClient = BrokenApi
with patch("app.controllers.application.QMessageBox.critical") as dialog:
    assert app_main.main() == 1
    assert "Cấu hình ứng dụng không hợp lệ." in dialog.call_args.args[2]
"""
    result = run_client_script(script)
    assert result.returncode == 0, result.stderr
