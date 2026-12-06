from app.controllers import application as _application

SocketClient = _application.SocketClient
SocketError = _application.SocketError
LoginDialog = _application.LoginDialog
MainWindow = _application.MainWindow
ADMIN_LIGHT = _application.ADMIN_LIGHT
LIGHT = _application.LIGHT
install_exception_handler = _application.install_exception_handler


def main(admin_only: bool = False):
    _application.SocketClient = SocketClient
    _application.SocketError = SocketError
    _application.LoginDialog = LoginDialog
    _application.MainWindow = MainWindow
    return _application.main(admin_only)


__all__ = [
    "SocketClient",
    "SocketError",
    "LoginDialog",
    "MainWindow",
    "ADMIN_LIGHT",
    "LIGHT",
    "install_exception_handler",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())
