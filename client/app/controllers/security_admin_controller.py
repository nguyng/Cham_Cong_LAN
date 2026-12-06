"""MOD-01 Client Controller (MVC Controller Layer): Security, Admin Settings, Backups, and Session."""

import json

from PySide6.QtWidgets import QMessageBox

from app.network.socket_client import SocketError
from app.ui.dialogs import Field, FormDialog
from app.ui.session_lifecycle import SessionLifecycleMixin


class SecurityAdminControllerMixin(SessionLifecycleMixin):
    """Coordinates Admin/Security actions, User Accounts, Backups, and Session Lifecycle."""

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
            "Bản ghi sẽ bị xóa vĩnh viễn. Dữ liệu phụ thuộc bắt buộc cũng bị xóa; "
            "các liên kết tùy chọn sẽ được gỡ."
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
            if resource == "shift-assignments":
                self.refresh_weekly_shift_table()
        except SocketError as exc:
            QMessageBox.warning(self, "Không thể xóa", str(exc))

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
        except SocketError as exc:
            QMessageBox.warning(self, "Không xử lý được", str(exc))

    def trigger_random_check(self, table):
        employees = [
            employee
            for employee in self.safe_get("/api/v1/employees", params={"active": True})
            if employee.get("active", True)
        ]
        if not employees:
            QMessageBox.information(
                self,
                "Chưa có nhân viên",
                "Không có nhân viên đang hoạt động trong phạm vi bạn quản lý.",
            )
            return
        dialog = FormDialog(
            "Gửi Random Check",
            [
                Field(
                    "employee_id",
                    "Nhân viên đang hoạt động",
                    "choice",
                    options=[
                        (
                            f"{employee.get('employee_code', '—')} — "
                            f"{employee.get('full_name', employee['id'])}",
                            employee["id"],
                        )
                        for employee in employees
                    ],
                )
            ],
            self,
        )
        if dialog.exec() != FormDialog.Accepted:
            return
        employee_id = dialog.values()["employee_id"]
        employee = next(item for item in employees if item["id"] == employee_id)
        if (
            QMessageBox.question(
                self,
                "Gửi xác minh hiện diện",
                f"Gửi Random Check tới {employee.get('full_name', employee_id)}?",
            )
            != QMessageBox.Yes
        ):
            return
        try:
            result = self.api.request("POST", f"/api/v1/random-checks/{employee_id}")
            self.load_table(table, "/api/v1/random-checks")
            QMessageBox.information(
                self,
                "Đã gửi Random Check",
                f"Yêu cầu #{result['id']} đã được gửi tới "
                f"{employee.get('full_name', employee_id)}.",
            )
        except SocketError as exc:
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
            except SocketError as exc:
                QMessageBox.warning(self, "Không đổi được vai trò", str(exc))

    def unlock_user(self, table):
        row = self.selected(table)
        if row:
            try:
                self.api.request("POST", f"/api/v1/users/{row['id']}/unlock")
                self.load_table(table, "/api/v1/users")
            except SocketError as exc:
                QMessageBox.warning(self, "Không mở khóa được tài khoản", str(exc))

    def mark_read(self, table):
        row = self.selected(table)
        if row:
            try:
                self.api.request("POST", f"/api/v1/notifications/{row['id']}/read")
                self.load_table(table, "/api/v1/notifications")
            except SocketError as exc:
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
            except (ValueError, SocketError) as exc:
                QMessageBox.warning(
                    self,
                    "Cấu hình không hợp lệ",
                    str(exc) if isinstance(exc, SocketError) else "Giá trị cấu hình không hợp lệ.",
                )

    def create_backup(self):
        try:
            result = self.api.request("POST", "/api/v1/admin/backup")
            QMessageBox.information(self, "Sao lưu thành công", result["filename"])
        except SocketError as exc:
            QMessageBox.warning(self, "Sao lưu thất bại", str(exc))

    def restore_backup(self):
        try:
            backups = self.api.request("GET", "/api/v1/admin/backups")
        except SocketError as exc:
            QMessageBox.warning(self, "Không tải được backup", str(exc))
            return
        if not backups:
            QMessageBox.information(self, "Khôi phục", "Chưa có bản sao lưu nào.")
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
        except SocketError as exc:
            QMessageBox.warning(self, "Khôi phục thất bại", str(exc))
