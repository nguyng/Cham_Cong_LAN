"""MOD-01 & MOD-04 Client Controller (MVC Controller Layer): Security, Random Checks, Admin Settings, Realtime & Session."""

import json
from datetime import UTC, datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from app.network.api import ApiError
from app.ui.dialogs import Field, FormDialog


class SecurityAdminControllerMixin:
    """Coordinates Random Checks, Security Alerts, User Accounts, System Settings, Backups, and WebSocket events."""

    def review(self, table, kind, approve):
        row = self.selected(table)
        if not row:
            return
        dialog = FormDialog("Xử lý yêu cầu", [Field("note", "Ghi chú", "multiline")], self)
        if dialog.exec() != FormDialog.Accepted:
            return
        endpoints = {
            "leave": f"/api/v1/leaves/{row['id']}/review",
            "adjustment": f"/api/v1/attendance/adjustments/{row['id']}/review",
            "alert": f"/api/v1/security-alerts/{row['id']}/resolve",
            "overtime": f"/api/v1/attendance/{row['id']}/overtime/review",
        }
        reloads = {
            "leave": "/api/v1/leaves?status=PENDING",
            "adjustment": "/api/v1/attendance/adjustments",
            "alert": "/api/v1/security-alerts?status=OPEN",
            "overtime": "/api/v1/attendance?overtime_status=PENDING",
        }
        try:
            self.api.request(
                "POST", endpoints[kind], json={"approve": approve, "note": dialog.values()["note"]}
            )
            self.load_table(table, reloads[kind])
        except ApiError as exc:
            QMessageBox.warning(self, "Không xử lý được", str(exc))

    def delete_record(self, table, resource, identifier_field="id"):
        row = self.selected(table)
        if not row:
            return
        identifier = row.get(identifier_field)
        if identifier is None:
            QMessageBox.warning(self, "Không thể xóa", "Dữ liệu đã chọn không có mã hợp lệ.")
            return
        message = (
            "Xóa bản ghi đã chọn?\n\n"
            "Dữ liệu danh mục, nhân viên và tài khoản sẽ được ngừng hoạt động "
            "để giữ lịch sử. Thiết bị và các bản ghi nghiệp vụ khác sẽ bị xóa vĩnh viễn."
        )
        if QMessageBox.question(self, "Xác nhận xóa", message) != QMessageBox.Yes:
            return
        try:
            self.api.request(
                "DELETE",
                f"/api/v1/admin/records/{resource}",
                params={"identifier": str(identifier)},
            )
            self.show_toast("Đã xử lý xóa bản ghi.")
            self.load_table(table, self.endpoint_for(table.property("page_name")))
        except ApiError as exc:
            QMessageBox.warning(self, "Không thể xóa", str(exc))

    def trigger_random_check(self, table):
        row = self.selected(table)
        if not row:
            return
        if not row.get("active", True):
            QMessageBox.warning(self, "Không thể xác minh", "Nhân viên này đã ngừng hoạt động.")
            return
        if (
            QMessageBox.question(
                self,
                "Gửi xác minh hiện diện",
                f"Gửi Random Check tới {row.get('full_name', row['id'])}?",
            )
            != QMessageBox.Yes
        ):
            return
        try:
            result = self.api.request("POST", f"/api/v1/random-checks/{row['id']}")
            QMessageBox.information(
                self,
                "Đã gửi Random Check",
                f"Yêu cầu #{result['id']} đã được gửi. Theo dõi tại trang Xác minh ngẫu nhiên.",
            )
        except ApiError as exc:
            QMessageBox.warning(self, "Không gửi được Random Check", str(exc))

    def change_role(self, table):
        row = self.selected(table)
        if not row:
            return
        dialog = FormDialog(
            "Đổi vai trò",
            [
                Field(
                    "role",
                    "Vai trò",
                    "choice",
                    options=[(x, x) for x in ("EMPLOYEE", "MANAGER", "ADMIN")],
                )
            ],
            self,
        )
        if dialog.exec() == FormDialog.Accepted:
            try:
                self.api.request(
                    "PATCH",
                    f"/api/v1/users/{row['id']}/role",
                    params={"role": dialog.values()["role"]},
                )
                self.load_table(table, "/api/v1/users")
            except ApiError as exc:
                QMessageBox.warning(self, "Không đổi được vai trò", str(exc))

    def unlock_user(self, table):
        row = self.selected(table)
        if row:
            try:
                self.api.request("POST", f"/api/v1/users/{row['id']}/unlock")
                self.load_table(table, "/api/v1/users")
            except ApiError as exc:
                QMessageBox.warning(self, "Không mở khóa được tài khoản", str(exc))

    def mark_read(self, table):
        row = self.selected(table)
        if row:
            try:
                self.api.request("POST", f"/api/v1/notifications/{row['id']}/read")
                self.load_table(table, "/api/v1/notifications")
            except ApiError as exc:
                QMessageBox.warning(self, "Không cập nhật được thông báo", str(exc))

    def change_password(self):
        fields = [
            Field("current_password", "Mật khẩu hiện tại", "password"),
            Field("new_password", "Mật khẩu mới", "password"),
        ]
        if (
            self.submit_dialog("Đổi mật khẩu", fields, "POST", "/api/v1/auth/change-password")
            is not None
        ):
            QMessageBox.information(self, "Đã đổi mật khẩu", "Hãy đăng nhập lại.")
            self.return_to_login()

    def update_setting(self, table):
        row = self.selected(table)
        fields = [
            Field("key", "Khóa", value=row.get("key") if row else ""),
            Field(
                "value",
                "JSON value",
                "multiline",
                value=json.dumps(row.get("value", {}) if row else {}, ensure_ascii=False),
            ),
            Field(
                "description", "Mô tả", value=row.get("description") if row else "", required=False
            ),
        ]
        dialog = FormDialog("Cập nhật cấu hình", fields, self)
        if dialog.exec() == FormDialog.Accepted:
            values = dialog.values()
            try:
                self.api.request(
                    "PUT",
                    f"/api/v1/settings/{values['key']}",
                    json={
                        "value": json.loads(values["value"]),
                        "description": values["description"],
                    },
                )
                self.load_table(table, "/api/v1/settings")
            except (ValueError, ApiError) as exc:
                QMessageBox.warning(self, "Cấu hình không hợp lệ", str(exc))

    def create_backup(self):
        try:
            result = self.api.request("POST", "/api/v1/admin/backup")
            QMessageBox.information(self, "Sao lưu thành công", result["filename"])
        except ApiError as exc:
            QMessageBox.warning(self, "Sao lưu thất bại", str(exc))

    def restore_backup(self):
        try:
            backups = self.api.request("GET", "/api/v1/admin/backups")
        except ApiError as exc:
            QMessageBox.warning(self, "Không tải được backup", str(exc))
            return
        if not backups:
            QMessageBox.information(self, "Khôi phục", "Chưa có bản sao lưu nào trên Server.")
            return
        fields = [
            Field(
                "filename",
                "Bản sao lưu",
                "choice",
                options=[
                    (f"{x['filename']} — {x['size_bytes']} bytes", x["filename"]) for x in backups
                ],
            )
        ]
        dialog = FormDialog("Chọn bản sao lưu", fields, self)
        if dialog.exec() != FormDialog.Accepted:
            return
        filename = dialog.values()["filename"]
        if (
            QMessageBox.warning(
                self,
                "Xác nhận khôi phục",
                f"Database hiện tại sẽ được thay bằng {filename}. Tiếp tục?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            self.api.request("POST", f"/api/v1/admin/restore/{filename}")
            QMessageBox.information(
                self,
                "Khôi phục thành công",
                "Dữ liệu đã được khôi phục. Hãy đăng nhập lại để tải trạng thái mới.",
            )
            self.return_to_login()
        except ApiError as exc:
            QMessageBox.warning(self, "Khôi phục thất bại", str(exc))

    def refresh_dashboard(self):
        if hasattr(self, "metrics") or hasattr(self, "admin_metrics"):
            try:
                params = {"mine": True} if self.employee_portal else None
                data = self.api.request("GET", "/api/v1/dashboard", params=params)
                for key, label in getattr(self, "metrics", {}).items():
                    label.setText(str(data.get(key, 0)))
                for key, label in getattr(self, "admin_metrics", {}).items():
                    label.setText(str(data.get(key, 0)))
                if hasattr(self, "chart_values"):
                    for index, key in enumerate(getattr(self, "metrics", {})):
                        self.chart_values.replace(index, float(data.get(key, 0)))
            except ApiError as exc:
                self.connection_state(False)
                if not self._dashboard_error_shown:
                    self._dashboard_error_shown = True
                    self.show_toast(f"Không cập nhật được tổng quan: {exc}", error=True)

    def realtime_message(self, payload):
        if payload.get("type") == "random_check":
            self.show_random_check(payload)
        elif payload.get("type") in (
            "attendance_changed",
            "leave_requested",
            "leave_cancelled",
            "security_alerts_updated",
        ):
            self.refresh_dashboard()
            if payload.get("type") == "attendance_changed":
                self.refresh_attendance_panel()

    def show_random_check(self, payload):
        try:
            expires_at = datetime.fromisoformat(payload["expires_at"].replace("Z", "+00:00"))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
        except (KeyError, TypeError, ValueError):
            QMessageBox.warning(self, "Random Check", "Yêu cầu xác minh không có hạn hợp lệ.")
            return

        dialog = QMessageBox(self)
        dialog.setWindowTitle("Random Check — Xác minh hiện diện")
        dialog.setIcon(QMessageBox.Question)
        dialog.setText("Bạn có đang làm việc tại máy đã đăng ký không?")
        dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        confirm_button = dialog.button(QMessageBox.Yes)
        confirm_button.setText("Xác nhận hiện diện")
        dialog.button(QMessageBox.No).setText("Không xác nhận")
        timer = QTimer(dialog)
        remaining = {"seconds": 0}

        def update_countdown():
            seconds = max(0, int((expires_at - datetime.now(UTC)).total_seconds() + 0.999))
            remaining["seconds"] = seconds
            dialog.setInformativeText(f"Thời gian còn lại: {seconds:02d} giây")
            if seconds <= 0:
                timer.stop()
                confirm_button.setEnabled(False)
                dialog.setText("Yêu cầu Random Check đã hết hạn.")
                QTimer.singleShot(1000, dialog.reject)

        timer.timeout.connect(update_countdown)
        update_countdown()
        if remaining["seconds"] > 0:
            timer.start(250)
        accepted = dialog.exec() == QMessageBox.Yes and remaining["seconds"] > 0
        timer.stop()
        if not accepted:
            return
        try:
            self.api.request(
                "POST",
                "/api/v1/random-checks/respond",
                json={"challenge_token": payload["challenge_token"]},
            )
            self.show_toast("Đã xác minh hiện diện thành công.")
        except ApiError as exc:
            QMessageBox.warning(self, "Xác minh thất bại", str(exc))

    def connection_state(self, connected):
        self.connection.setText("● Đã kết nối" if connected else "● Mất kết nối — đang thử lại")
        self.connection.setStyleSheet("color: #22C55E" if connected else "color: #EF4444")
        if connected:
            self._realtime_ever_connected = True
            self._local_server_shutdown_generation += 1
            self._dashboard_error_shown = False
            self._realtime_error_shown = False
        elif self._realtime_ever_connected and getattr(self.api, "local_server", False):
            self._local_server_shutdown_generation += 1
            generation = self._local_server_shutdown_generation
            QTimer.singleShot(
                2500,
                lambda current=generation: self._close_after_local_server_loss(current),
            )

    def _close_after_local_server_loss(self, generation):
        if (
            generation != self._local_server_shutdown_generation
            or self._session_end_emitted
        ):
            return
        self.connection.setText("● Server nội bộ đã dừng — đang đóng ứng dụng")
        self.close()

    def realtime_error(self, message):
        self.connection_state(False)
        self.connection.setToolTip(message)
        if not self._realtime_error_shown:
            self._realtime_error_shown = True
            self.show_toast(message, error=True)

    def logout(self):
        try:
            self.api.request("POST", "/api/v1/auth/logout")
        except ApiError as exc:
            if (
                QMessageBox.question(
                    self,
                    "Không kết nối được Server",
                    f"Không thể thu hồi phiên trên Server: {exc}\nVẫn đăng xuất?",
                )
                != QMessageBox.Yes
            ):
                return
        self.return_to_login()

    def return_to_login(self):
        """End the current UI session without terminating the desktop process."""
        self.api.clear_session()
        self._logout_requested = True
        self._finish_session(logged_out=True)

    def _finish_session(self, logged_out):
        if self._session_end_emitted:
            return
        self.realtime.stop()
        self.realtime.wait(2000)
        self._session_end_emitted = True
        if logged_out:
            self.hide()
        self.session_ended.emit(logged_out)
