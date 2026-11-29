"""MOD-03 / MOD-05 Client Controller (MVC Controller Layer): Leave Requests, Leave Types & Balances."""

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QMessageBox

from app.network.api import ApiError
from app.ui.dialogs import Field
from app.ui.leave_portal import LeavePortalMixin


class LeaveControllerMixin(LeavePortalMixin):
    """Coordinates leave request creation/cancellation and admin leave type/balance management."""

    def create_leave_type(self, table):
        fields = [
            Field("code", "Mã"),
            Field("name", "Tên loại nghỉ"),
            Field("paid", "Có lương", "bool", True),
            Field("deduct_balance", "Trừ quỹ phép", "bool", True),
        ]
        if self.submit_dialog("Thêm loại nghỉ", fields, "POST", "/api/v1/leave-types"):
            self.load_table(table, "/api/v1/leave-types")

    def edit_leave_type(self, table):
        row = self.selected(table)
        if not row:
            return
        fields = [
            Field("code", "Mã", value=row.get("code")),
            Field("name", "Tên loại nghỉ", value=row.get("name")),
            Field("paid", "Có lương", "bool", row.get("paid")),
            Field("deduct_balance", "Trừ quỹ phép", "bool", row.get("deduct_balance")),
        ]
        if self.submit_dialog("Sửa loại nghỉ", fields, "PUT", f"/api/v1/leave-types/{row['id']}"):
            self.load_table(table, "/api/v1/leave-types")

    def set_leave_balance(self, table):
        try:
            employees = self.api.request("GET", "/api/v1/employees", params={"active": True})
            leave_types = self.api.request("GET", "/api/v1/leave-types")
        except ApiError as exc:
            QMessageBox.warning(self, "Không tải được danh mục", str(exc))
            return
        if not employees or not leave_types:
            QMessageBox.information(
                self,
                "Chưa đủ dữ liệu",
                "Cần có nhân viên và loại nghỉ phép trước khi cấp quỹ phép.",
            )
            return
        fields = [
            Field(
                "employee_id",
                "Nhân viên",
                "choice",
                options=[(f"{x['employee_code']} — {x['full_name']}", x["id"]) for x in employees],
            ),
            Field(
                "leave_type_id",
                "Loại nghỉ",
                "choice",
                options=[(x["name"], x["id"]) for x in leave_types],
            ),
            Field("year", "Năm", "int", QDate.currentDate().year()),
            Field("allocated_days", "Số ngày cấp", "decimal"),
        ]
        if self.submit_dialog("Cấp quỹ phép", fields, "PUT", "/api/v1/leave-balances"):
            self.load_table(table, "/api/v1/leave-balances")
