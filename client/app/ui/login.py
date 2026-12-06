from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.network.socket_client import SocketError
from app.ui.icons import decorate_button


class LoginDialog(QDialog):
    def __init__(self, api, admin_only=False):
        super().__init__()
        self.api = api
        self.admin_only = admin_only
        self.setObjectName("adminLogin" if admin_only else "employeeLogin")
        self.setWindowTitle(
            "Đăng nhập quản trị — LAN Attendance"
            if admin_only
            else "Đăng nhập nhân viên — LAN Attendance"
        )
        self.setMinimumSize(480, 390)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(55, 45, 55, 45)
        title = QLabel("ADMIN CONTROL CENTER" if admin_only else "LAN Attendance")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        subtitle = QLabel(
            "Cổng quản trị hệ thống — chỉ dành cho Admin/Manager"
            if admin_only
            else "Cổng chấm công dành cho nhân viên"
        )
        subtitle.setObjectName("subtitle")
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        form = QFormLayout()
        self.username = QLineEdit()
        self.password = QLineEdit()
        self.username.setPlaceholderText("Nhập tên đăng nhập")
        self.password.setPlaceholderText("Nhập mật khẩu")
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow("Tên đăng nhập", self.username)
        form.addRow("Mật khẩu", self.password)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        discover = QPushButton("Tìm máy chủ")
        discover.setProperty("secondary", True)
        login = QPushButton("Đăng nhập")
        decorate_button(discover)
        decorate_button(login)
        discover.setMinimumWidth(150)
        login.setMinimumWidth(150)
        discover.clicked.connect(self.find_server)
        login.clicked.connect(self.submit)
        self.password.returnPressed.connect(self.submit)
        buttons.addWidget(discover)
        buttons.addWidget(login)
        layout.addLayout(buttons)
        self.server = QLabel(self.api.server_address)
        self.server.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.server)

    def find_server(self):
        try:
            address = self.api.discover()
        except (SocketError, OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, SocketError) else "Không thể tìm máy chủ trong mạng."
            QMessageBox.warning(self, "Không tìm thấy máy chủ", message)
            return
        if address:
            try:
                self.api.set_server(address)
            except SocketError as exc:
                QMessageBox.warning(self, "Không thể lưu địa chỉ máy chủ", str(exc))
                return
            self.server.setText(self.api.server_address)
        else:
            QMessageBox.warning(
                self,
                "Không tìm thấy máy chủ",
                "Hãy kiểm tra máy chủ đang chạy và thiết bị đang cùng mạng.",
            )

    def submit(self):
        username = self.username.text().strip()
        password = self.password.text()
        if not username or not password:
            QMessageBox.warning(
                self,
                "Thiếu thông tin đăng nhập",
                "Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.",
            )
            (self.username if not username else self.password).setFocus()
            return
        try:
            self.api.login(
                username,
                password,
                register_device=not self.admin_only,
            )
        except SocketError as exc:
            QMessageBox.critical(self, "Đăng nhập thất bại", str(exc))
            return
        self.accept()
