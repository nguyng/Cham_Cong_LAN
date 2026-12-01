"""MOD-05 Client Controller (MVC Controller Layer): Payroll Calculation UI & Excel/PDF Report Export."""

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QComboBox, QDateEdit, QFileDialog, QMessageBox

from ..files import write_bytes_atomic
from app.network.api import ApiError
from app.ui.excel_export import styled_workbook_bytes
from app.ui.payroll_ui import PayrollUiMixin


class ReportingPayrollControllerMixin(PayrollUiMixin):
    """Coordinates Payroll calculation requests, profile updates, and Excel/PDF file exports."""

    def export_report(self, extension, table=None):
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu báo cáo", f"attendance.{extension}", f"*.{extension}"
        )
        if not path:
            return
        if not path.lower().endswith(f".{extension}"):
            path += f".{extension}"
        params = {}
        for key, widget in self.table_filters.get(table, {}).items():
            if isinstance(widget, QDateEdit):
                value = widget.date().toString("yyyy-MM-dd")
            elif isinstance(widget, QComboBox):
                value = widget.currentData()
            else:
                value = widget.text().strip()
            if value is not None and value != "":
                params[key] = value
        params.setdefault("start", QDate.currentDate().addMonths(-1).toString("yyyy-MM-dd"))
        params.setdefault("end", QDate.currentDate().toString("yyyy-MM-dd"))
        try:
            content = self.api.download(f"/api/v1/reports/attendance.{extension}", params)
            write_bytes_atomic(path, content)
            self.show_toast(f"Đã xuất báo cáo: {path}")
        except (OSError, ApiError) as exc:
            QMessageBox.warning(self, "Không xuất được báo cáo", str(exc))

    def export_table_excel(self, table):
        if table.rowCount() == 0 or table.columnCount() == 0:
            QMessageBox.information(
                self, "Chưa có dữ liệu", "Không có dữ liệu đang hiển thị để xuất file."
            )
            return
        page_name = str(table.property("page_name") or "bao_cao")
        safe_name = "".join(character if character.isalnum() else "_" for character in page_name)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Xuất dữ liệu đang hiển thị",
            f"{safe_name}.xlsx",
            "Excel Workbook (*.xlsx)",
        )
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            headers = [
                table.horizontalHeaderItem(column).text()
                if table.horizontalHeaderItem(column)
                else f"Cột {column + 1}"
                for column in range(table.columnCount())
            ]
            rows = [
                [
                    table.item(row, column).text() if table.item(row, column) else ""
                    for column in range(table.columnCount())
                ]
                for row in range(table.rowCount())
            ]
            content = styled_workbook_bytes(page_name, headers, rows)
            write_bytes_atomic(path, content)
            self.show_toast(f"Đã xuất dữ liệu: {path}")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Không xuất được file", str(exc))
