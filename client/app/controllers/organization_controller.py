"""MOD-02 & MOD-03 Client Controller (MVC Controller Layer): Organization, HR, Shifts, Assignments & Devices."""

from PySide6.QtWidgets import QMessageBox

from app.network.socket_client import SocketError
from app.ui.dialogs import Field, FormDialog


class OrganizationControllerMixin:
    """Handles user actions for Employees, Departments, Positions, Shifts, Shift Assignments, and Devices."""

    def create_employee(self, table):
        try:
            departments, positions = (
                self.api.request("GET", "/api/v1/departments", params={"active": True}),
                self.api.request("GET", "/api/v1/positions", params={"active": True}),
            )
        except SocketError as exc:
            QMessageBox.warning(self, "Không tải được danh mục", str(exc))
            return
        if not departments or not positions:
            QMessageBox.information(
                self,
                "Cần thiết lập danh mục",
                "Hãy tạo ít nhất một Phòng ban và một Chức vụ trước khi thêm nhân viên.",
            )
            return
        fields = [
            Field("employee_code", "Mã nhân viên"),
            Field("full_name", "Họ tên"),
            Field("email", "Email"),
            Field("phone", "Điện thoại", required=False),
            Field(
                "department_id",
                "Phòng ban",
                "choice",
                options=[(x["name"], x["id"]) for x in departments],
            ),
            Field(
                "position_id",
                "Chức vụ",
                "choice",
                options=[(x["name"], x["id"]) for x in positions],
            ),
            Field("hire_date", "Ngày vào làm", "date"),
            Field("username", "Username"),
            Field("temporary_password", "Mật khẩu tạm", "password"),
            Field(
                "role",
                "Vai trò",
                "choice",
                options=[(x, x) for x in ("EMPLOYEE", "MANAGER", "ADMIN")],
            ),
        ]
        if self.submit_dialog("Thêm nhân viên", fields, "POST", "/api/v1/employees"):
            self.load_table(table, "/api/v1/employees")

    def edit_employee(self, table):
        row = self.selected(table)
        if not row:
            return
        departments = self.api.request("GET", "/api/v1/departments", params={"active": True})
        positions = self.api.request("GET", "/api/v1/positions", params={"active": True})
        fields = [
            Field("full_name", "Họ tên", value=row.get("full_name")),
            Field("email", "Email", value=row.get("email")),
            Field("phone", "Điện thoại", value=row.get("phone"), required=False),
            Field(
                "department_id",
                "Phòng ban",
                "choice",
                row.get("department_id"),
                [(x["name"], x["id"]) for x in departments],
            ),
            Field(
                "position_id",
                "Chức vụ",
                "choice",
                row.get("position_id"),
                [(x["name"], x["id"]) for x in positions],
            ),
            Field("hire_date", "Ngày vào làm", "date", row.get("hire_date")),
        ]
        if self.submit_dialog("Sửa nhân viên", fields, "PUT", f"/api/v1/employees/{row['id']}"):
            self.load_table(table, "/api/v1/employees")

    def toggle_employee(self, table):
        row = self.selected(table)
        if row:
            try:
                self.api.request(
                    "PATCH",
                    f"/api/v1/employees/{row['id']}/active",
                    params={"active": not row["active"]},
                )
                self.load_table(table, "/api/v1/employees")
            except SocketError as exc:
                QMessageBox.warning(self, "Không cập nhật được nhân viên", str(exc))

    def create_department(self, table):
        employees = self.safe_get("/api/v1/employees", params={"active": True})
        fields = [
            Field("code", "Mã"),
            Field("name", "Tên"),
            Field(
                "manager_employee_id",
                "Người quản lý",
                "choice",
                options=[("Chưa gán", None)]
                + [(f"{x['employee_code']} — {x['full_name']}", x["id"]) for x in employees],
                required=False,
            ),
        ]
        if self.submit_dialog("Thêm phòng ban", fields, "POST", "/api/v1/departments"):
            self.load_table(table, "/api/v1/departments")

    def edit_department(self, table):
        row = self.selected(table)
        if not row:
            return
        employees = self.safe_get("/api/v1/employees", params={"active": True})
        fields = [
            Field("code", "Mã", value=row.get("code")),
            Field("name", "Tên", value=row.get("name")),
            Field(
                "manager_employee_id",
                "Người quản lý",
                "choice",
                row.get("manager_employee_id"),
                [("Chưa gán", None)]
                + [(f"{x['employee_code']} — {x['full_name']}", x["id"]) for x in employees],
                required=False,
            ),
        ]
        if self.submit_dialog("Sửa phòng ban", fields, "PUT", f"/api/v1/departments/{row['id']}"):
            self.load_table(table, "/api/v1/departments")

    def create_position(self, table):
        fields = [Field("code", "Mã"), Field("name", "Tên chức vụ")]
        if self.submit_dialog("Thêm chức vụ", fields, "POST", "/api/v1/positions"):
            self.load_table(table, "/api/v1/positions")

    def edit_position(self, table):
        row = self.selected(table)
        if not row:
            return
        fields = [
            Field("code", "Mã", value=row.get("code")),
            Field("name", "Tên chức vụ", value=row.get("name")),
        ]
        if self.submit_dialog("Sửa chức vụ", fields, "PUT", f"/api/v1/positions/{row['id']}"):
            self.load_table(table, "/api/v1/positions")

    def create_shift(self, table):
        fields = [
            Field("code", "Mã ca"),
            Field("name", "Tên ca"),
            Field("start_time", "Giờ bắt đầu", "time"),
            Field("end_time", "Giờ kết thúc", "time"),
            Field("break_minutes", "Phút nghỉ", "int"),
            Field("late_grace_minutes", "Ân hạn muộn", "int"),
            Field("early_grace_minutes", "Ân hạn về sớm", "int"),
        ]
        if self.submit_dialog("Thêm ca", fields, "POST", "/api/v1/shifts"):
            self.load_table(table, "/api/v1/shifts")

    def edit_shift(self, table):
        row = self.selected(table)
        if not row:
            return
        fields = [
            Field("code", "Mã ca", value=row.get("code")),
            Field("name", "Tên ca", value=row.get("name")),
            Field("start_time", "Giờ bắt đầu", "time", row.get("start_time")),
            Field("end_time", "Giờ kết thúc", "time", row.get("end_time")),
            Field("break_minutes", "Phút nghỉ", "int", row.get("break_minutes")),
            Field("late_grace_minutes", "Ân hạn muộn", "int", row.get("late_grace_minutes", 0)),
            Field("early_grace_minutes", "Ân hạn về sớm", "int", row.get("early_grace_minutes", 0)),
        ]
        if self.submit_dialog("Sửa ca", fields, "PUT", f"/api/v1/shifts/{row['id']}"):
            self.load_table(table, "/api/v1/shifts")

    def assign_shift(self, table):
        try:
            employees, shifts = (
                self.api.request("GET", "/api/v1/employees", params={"active": True}),
                self.api.request("GET", "/api/v1/shifts", params={"active": True}),
            )
        except SocketError as exc:
            QMessageBox.warning(self, "Không tải được danh mục", str(exc))
            return
        if not employees or not shifts:
            QMessageBox.information(
                self,
                "Chưa đủ dữ liệu",
                "Cần có nhân viên và ca làm trước khi thực hiện phân ca.",
            )
            return
        fields = [
            Field(
                "employee_id",
                "Nhân viên",
                "choice",
                options=[(f"{x['employee_code']} — {x['full_name']}", x["id"]) for x in employees],
            ),
            Field("shift_id", "Ca", "choice", options=[(x["name"], x["id"]) for x in shifts]),
            Field("start_date", "Từ ngày", "date"),
            Field("end_date", "Đến ngày", "date"),
            Field("weekdays", "Ngày áp dụng", "weekdays", [0, 1, 2, 3, 4]),
        ]
        dialog = FormDialog("Phân ca", fields, self)
        if dialog.exec() == FormDialog.Accepted:
            values = dialog.values()
            try:
                self.api.request("POST", "/api/v1/shift-assignments", json=values)
                self.load_table(table, "/api/v1/shift-assignments")
            except SocketError as exc:
                QMessageBox.warning(self, "Không phân ca được", str(exc))

    def approve_device(self, table, approved):
        row = self.selected(table)
        if row:
            try:
                self.api.request(
                    "PATCH",
                    f"/api/v1/devices/{row['id']}/approve",
                    params={"approved": approved},
                )
                self.load_table(table, "/api/v1/devices")
            except SocketError as exc:
                QMessageBox.warning(self, "Không cập nhật được thiết bị", str(exc))

    def remove_device(self, table):
        row = self.selected(table)
        if not row:
            return
        message = (
            f"Xóa thiết bị {row.get('device_name') or '#' + str(row['id'])} của "
            f"{row.get('full_name') or 'nhân viên này'}?\n\n"
            "Thiết bị sẽ bị thu hồi quyền chấm công. Nếu đã có lịch sử chấm công, "
            "hệ thống sẽ lưu trữ thiết bị thay vì xóa lịch sử."
        )
        if QMessageBox.question(self, "Xóa thiết bị cũ", message) != QMessageBox.Yes:
            return
        try:
            result = self.api.request("DELETE", f"/api/v1/devices/{row['id']}")
            notice = (
                "Đã lưu trữ và thu hồi thiết bị cũ."
                if result.get("archived")
                else "Đã xóa thiết bị cũ."
            )
            self.show_toast(notice)
            self.load_table(table, "/api/v1/devices")
        except SocketError as exc:
            QMessageBox.warning(self, "Không xóa được thiết bị", str(exc))

    def deactivate(self, table, resource):
        row = self.selected(table)
        if not row:
            return
        if QMessageBox.question(self, "Xác nhận", "Ngừng sử dụng mục đã chọn?") != QMessageBox.Yes:
            return
        try:
            self.api.request("DELETE", f"/api/v1/{resource}/{row['id']}")
            self.load_table(
                table,
                self.endpoint_for(
                    {
                        "departments": "Phòng ban",
                        "positions": "Chức vụ",
                        "shifts": "Ca làm",
                        "leave-types": "Loại nghỉ phép",
                    }[resource]
                ),
            )
        except SocketError as exc:
            QMessageBox.warning(self, "Không thực hiện được", str(exc))
