import os
import subprocess
import sys
from pathlib import Path


def test_server_dashboard_start_stop_monitoring_and_txt_export():
    root = Path(__file__).resolve().parents[1]
    script = r"""
import json
import socket
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from app.services.server_monitor import ServerMonitor
from server_ui import ServerWindow

app = QApplication([])
palette = app.palette()
palette.setColor(QPalette.ColorRole.WindowText, QColor("#ffffff"))
palette.setColor(QPalette.ColorRole.Text, QColor("#ffffff"))
app.setPalette(palette)
monitor = ServerMonitor()
window = ServerWindow("127.0.0.1", 0, monitor=monitor, auto_start=False)
window.show()
app.processEvents()
foreground = window.logs_table.palette().color(QPalette.ColorRole.Text)
channels = []
for channel in (foreground.redF(), foreground.greenF(), foreground.blueF()):
    channels.append(
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
    )
luminance = 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
assert 1.05 / (luminance + 0.05) >= 4.5
window.controller.start()
deadline = time.monotonic() + 5
while monitor.server_snapshot()["status"] != "running" and time.monotonic() < deadline:
    app.processEvents()
    time.sleep(0.01)
assert monitor.server_snapshot()["status"] == "running"
window.refresh()
bound_port = monitor.server_snapshot()["port"]
assert bound_port > 0
assert f"127.0.0.1:{bound_port}" in window.bind_card_value.text()
assert "HOẠT ĐỘNG" in window.status_label.text()
assert window.clients_table.horizontalHeaderItem(0).text() == "IP Client"
assert window.clients_table.horizontalHeaderItem(1).text() == "Port Client"
assert any(
    window.logs_table.item(row, 5).text() == "server.started"
    and str(bound_port) in window.logs_table.item(row, 8).text()
    for row in range(window.logs_table.rowCount())
)

client_socket = socket.create_connection(("127.0.0.1", bound_port))
deadline = time.monotonic() + 5
while not monitor.clients_snapshot() and time.monotonic() < deadline:
    app.processEvents()
    time.sleep(0.01)
window.refresh()
assert window.clients_table.rowCount() == 1
assert window.clients_table.item(0, 0).text() == "127.0.0.1"
assert window.clients_table.item(0, 1).text() == str(client_socket.getsockname()[1])
client_socket.close()
deadline = time.monotonic() + 5
while monitor.clients_snapshot() and time.monotonic() < deadline:
    app.processEvents()
    time.sleep(0.01)
window.refresh()
assert any(
    window.logs_table.item(row, 5).text() == "socket.connect"
    for row in range(window.logs_table.rowCount())
)
assert any(
    window.logs_table.item(row, 5).text() == "socket.disconnect"
    for row in range(window.logs_table.rowCount())
)

window.controller.stop()
window.controller.wait()
assert monitor.server_snapshot()["status"] == "stopped"

monitor.client_connected("client-1", "192.168.1.30", 43210)
monitor.update_client("client-1", machine="Máy quầy", employee="Nhân viên A", status="Đang xử lý")
monitor.record_packet(
    ip="192.168.1.30",
    port=43210,
    machine="Máy quầy",
    employee="Nhân viên A",
    packet_type="command",
    command="attendance.check_in",
    payload=json.dumps({"password": "private-value", "action": "check-in"}).encode(),
    duration_ms=8.2,
    result_code=200,
    response_body=b'{"status":"OPEN"}',
)
file_payload = b"\x00private-file-content\xff"
monitor.record_packet(
    ip="192.168.1.30",
    port=43210,
    machine="Máy quầy",
    employee="Nhân viên A",
    packet_type="Tệp",
    command="file.receive",
    payload=file_payload,
    duration_ms=3.1,
    result_code=200,
    response_body=b'{"size_bytes":24}',
)
window.refresh()
assert window.clients_table.rowCount() == 1
assert window.logs_table.rowCount() >= 5
assert "private-value" not in window.logs_table.item(window.logs_table.rowCount() - 1, 6).text()
assert "private-file-content" not in window.logs_table.item(window.logs_table.rowCount() - 1, 6).text()
assert "Dữ liệu tệp" in window.logs_table.item(window.logs_table.rowCount() - 1, 6).text()

monitor.record_packet(
    ip="192.168.1.30",
    port=43210,
    machine="Máy quầy",
    employee="Nhân viên A",
    packet_type="command",
    command="test.log_detail",
    payload=b'{"message":"test"}',
    duration_ms=1.2,
    result_code=200,
    response_body=b'{"status":"ok"}',
)
window.refresh()
detail_row = next(
    row
    for row in range(window.logs_table.rowCount())
    if window.logs_table.item(row, 5).text() == "test.log_detail"
)
with (
    patch("server_ui.QMessageBox.exec", return_value=0),
    patch("server_ui.QMessageBox.setStyleSheet") as detail_style,
    patch("server_ui.QMessageBox.setText") as detail_text,
):
    window._show_log_details(detail_row, 0)
    style = detail_style.call_args.args[0]
    assert style.count("#ffffff") >= 2
    assert style.count("#000000") >= 2
    assert "test.log_detail" in detail_text.call_args.args[0]

with tempfile.TemporaryDirectory() as directory:
    destination = Path(directory) / "server-log.txt"
    with patch(
        "server_ui.QFileDialog.getSaveFileName",
        return_value=(str(destination), "Tệp văn bản (*.txt)"),
    ):
        window.export_logs()
    assert destination.is_file()
    exported = destination.read_text(encoding="utf-8-sig")
    assert "NHẬT KÝ SERVER" in exported
    assert "Lệnh: attendance.check_in" in exported
    assert "IP Client: 192.168.1.30" in exported
    assert "Port Client: 43210" in exported
    assert "Lệnh: test.log_detail" in exported
    assert "private-value" not in exported

occupied_socket = socket.socket()
occupied_socket.bind(("127.0.0.1", 0))
occupied_socket.listen()
error_monitor = ServerMonitor()
error_window = ServerWindow(
    "127.0.0.1",
    occupied_socket.getsockname()[1],
    monitor=error_monitor,
    auto_start=False,
)
with patch("server_ui.QMessageBox.critical") as error_dialog:
    error_window.start_button.click()
    deadline = time.monotonic() + 5
    while error_monitor.server_snapshot()["status"] != "error" and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    error_window.refresh()
    error = error_monitor.server_snapshot()["error"]
    assert error
    assert not error_window.error_label.isHidden()
    assert error in error_dialog.call_args.args[2]
    error_window.refresh()
    assert error_dialog.call_count == 1
error_window.close()
occupied_socket.close()

window.close()
print("SERVER_UI_OK")
"""
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = os.pathsep.join(
        (str(root / "server"), str(root))
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "SERVER_UI_OK" in result.stdout
