"""MOD-04 Client Controller (MVC Controller Layer): GPS Geofencing Attendance & Adjustment Requests."""

from PySide6.QtWidgets import QMessageBox

from app.network.api import ApiError
from app.ui.attendance_portal import AttendancePortalMixin
from app.ui.dialogs import Field, FormDialog


class AttendanceControllerMixin(AttendancePortalMixin):
    """Coordinates employee check-in/out, GPS reading, and attendance adjustment requests."""

    def request_adjustment(self, table):
        row = self.selected(table)
        if not row:
            return
        fields = [
            Field(
                "proposed_check_in", "Check-in ISO", value=row.get("check_in_at"), required=False
            ),
            Field(
                "proposed_check_out", "Check-out ISO", value=row.get("check_out_at"), required=False
            ),
            Field("reason", "Lý do", "multiline"),
        ]
        dialog = FormDialog("Yêu cầu điều chỉnh", fields, self)
        if dialog.exec() == FormDialog.Accepted:
            try:
                self.api.request(
                    "POST",
                    "/api/v1/attendance/adjustments",
                    json={"attendance_id": row["id"], **dialog.values()},
                )
                QMessageBox.information(self, "Đã gửi", "Yêu cầu đang chờ quản lý xem xét.")
            except ApiError as exc:
                QMessageBox.warning(self, "Không gửi được", str(exc))
