# Hệ Thống Chấm Công Trực Tuyến Hawa's Food Đà Nẵng — Hướng Dẫn Kỹ Thuật Python

> **Học phần**: Mạng máy tính / Lập trình mạng  
> **Đơn vị đào tạo**: Khoa Công Nghệ Thông Tin — Trường Đại học Kiến Trúc Đà Nẵng  
> **Người hướng dẫn khoa học**: TS. Đặng Hùng Vĩ  
> **Đề tài**: Xây dựng hệ thống quản lý và chấm công trực tuyến định vị Geofencing thời gian thực cho Quán Hawa's Food Đà Nẵng  
> **Nhóm thực hiện**: Huan rose và dong bon (Lớp 23CT1)  
> **Thành viên**: Ngô Đức An (Trưởng nhóm), Nguyễn Văn Nguyên, Trần Đức Trí, Nguyễn Ngọc Thương, Vũ Huy Hoàng  
> **Tài liệu phân tích chính thức**: [BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx](BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx), [phan_tich_du_an_cham_cong.md](phan_tich_du_an_cham_cong.md) và [Module_ChamCong_LAN.md](Module_ChamCong_LAN.md)

---

## 1. Kiến Trúc Triển Khai Thực Tế

Toàn bộ hệ thống được xây dựng và tối ưu hoàn toàn trên nền tảng **Python hiện đại**:
- **Truyền thông**: TCP socket thuần (cổng `8000`) cho lệnh, tệp nhị phân và realtime; UDP Discovery `37020`. Không dùng HTTP/HTTPS, REST/web API, WebSocket hay microservice.
- **Giao diện Client/Admin**: PySide6 (Qt) Native Desktop Application (`AttendanceClient` và `AttendanceAdmin`).
- **Cơ sở dữ liệu**: SQLite tập trung tại máy Server (`server/data/attendance.db`) với chế độ WAL (Write-Ahead Logging), Foreign Keys và ACID Transaction.
- **Bảo mật & Định danh**: JWT Token (RFC 7519), băm mật khẩu Argon2 và phân quyền RBAC 5 vai trò.
- **Định vị Geofencing**: Giải thuật khoảng cách hình cầu Haversine chạy tại Server với bán kính chuẩn $R = 50\,\text{m}$ quanh cơ sở Hawa's Food Đà Nẵng.

### Giao tiếp TCP

Mỗi frame TCP bắt đầu bằng tiền tố độ dài header 4 byte (big-endian), tiếp theo là header
JSON và payload tùy chọn. Client gửi lệnh nghiệp vụ bằng mã như `auth.login`,
`attendance.check_in` hoặc `reports.attendance_xlsx`; packet không mang URL, HTTP method,
hay query string. Tham số
đường dẫn và bộ lọc được truyền trong `arguments`, thông tin đăng nhập trong `credentials`,
còn payload là JSON UTF-8 hoặc dữ liệu nhị phân:

```json
{
  "kind": "command",
  "command": "system.health",
  "arguments": {"path": {}, "query": {}},
  "credentials": {"token": null},
  "payload_length": 0
}
```

Server dispatch trực tiếp tới hàm xử lý nghiệp vụ, trả kết quả trên cùng kết nối TCP và không
dựng HTTP request hay chạy một web framework.

Với tệp, Client gửi header `kind: "file"`, tên tệp, token phiên và payload nhị phân trên cùng
frame TCP. Server yêu cầu phiên đăng nhập hợp lệ, kiểm tra tên, tính dung lượng và SHA-256 rồi
trả kết quả qua socket; nội dung tệp không được lưu tự động trên máy chủ. Client có thể dùng
`SocketClient.send_file(...)` để gửi tệp.

Các hàm nghiệp vụ được gọi trực tiếp trong cùng tiến trình thông qua bộ đăng ký lệnh nội bộ.
Runtime không có web framework, ASGI server hay HTTP listener. Command ID trên dây không chứa
URL hay HTTP method.

### Tổ chức mã nguồn theo MVC và nghiệp vụ TCP

Mã nguồn được tách theo trách nhiệm để dễ bảo trì:

- **Model**: `server/app/models/`, `server/app/database/` và lớp kết nối TCP ở
  `client/app/network/socket_client.py`.
- **View**: giao diện Client/Admin trong `client/app/ui/`; dashboard Server trong
  `server/app/views/server_dashboard.py`.
- **Controller**: điều phối Client/Admin trong `client/app/controllers/application.py`;
  vòng đời socket Server trong `server/app/controllers/server_controller.py`.
- **Nghiệp vụ và giao thức**: các command handler trong `server/app/operations/handlers/`,
  đăng ký tại `server/app/operations/registry.py`; `server/app/services/socket_dispatcher.py`
  chuyển command ID đến handler trên cùng tiến trình. `server/app/services/socket_server.py`
  quản lý TCP listener và frame tin nhắn.

Các launcher gốc như `client_launcher.py`, `admin_launcher.py` và `server_launcher.py`
là điểm chạy ứng dụng. `client/app/main.py` và `server_ui.py` vẫn được giữ để tương thích
với các điểm gọi hiện có.

---

## 2. Khởi Động Nhanh Cho Lập Trình Viên

### Bước 1: Chuẩn bị môi trường và cấu hình
```powershell
.\scripts\setup.ps1
if (-not (Test-Path 'server\.env')) { Copy-Item 'server\.env.example' 'server\.env' }
```

### Bước 2: Nâng cấp CSDL và nạp dữ liệu kiểm thử Hawa's Food
```powershell
cd server
..\.venv\Scripts\python.exe -m alembic upgrade head
cd ..
.\.venv\Scripts\python.exe .\scripts\seed_sample_data.py --database .\server\data\attendance.db
```

### Bước 3: Khởi Động giao diện Server
```powershell
.\.venv\Scripts\python.exe server_launcher.py
```
Server mở giao diện quản lý và tự bật TCP socket theo cấu hình. Giao diện hiển thị địa chỉ IP LAN
và port đang phục vụ, trạng thái bật/tắt, client đang kết nối, lệnh/gói tin nhận được, thời gian
xử lý và kết quả trả về. IP và port của từng client được tách thành cột riêng ở cả bảng client
và nhật ký; kết nối, ngắt kết nối và các gói tin đều được ghi lại. Nhấn đúp một dòng nhật ký để
xem chi tiết trên hộp thoại nền trắng, chữ đen; nút **Xuất nhật ký TXT** lưu nhật ký dạng văn bản
dễ đọc để kiểm tra. Bảng hiển thị tối đa
1.000 sự kiện mới nhất; bộ đệm và tệp xuất
giới hạn ở 5.000 bản ghi. Nếu socket không khởi động được hoặc server dừng do lỗi, giao diện
hiện hộp thoại ghi rõ nguyên nhân và giữ thông tin lỗi trên bảng điều khiển. Nút **Tắt Server**
chỉ dừng socket, còn **Bật Server** khởi động lại.

Muốn chạy chế độ console thay cho giao diện:
```powershell
.\.venv\Scripts\python.exe server_launcher.py --console
```

### Bước 4: Mở ứng dụng Nhân viên & Quản trị (Ở cửa sổ Terminal riêng)
- **Giao diện Nhân viên (Attendance Client)**:
  ```powershell
  .\.venv\Scripts\python.exe client_launcher.py
  ```
  Nhân viên có thể xem lịch sử chấm công cá nhân tại **Lịch sử** và bảng lương của mình theo
  tháng/năm tại **Bảng lương của tôi**.
- **Giao diện Quản trị / Quản lý ca (Attendance Admin)**:
  ```powershell
  .\.venv\Scripts\python.exe admin_launcher.py
  ```

---

## 3. Tài Khoản Kiểm Thử Nghiệp Vụ Có Sẵn

Database đã được nạp sẵn bộ dữ liệu mẫu chuẩn của quán Hawa's Food:

| Vai trò | Tên đăng nhập | Mật khẩu | Phạm vi & Đặc quyền |
|---|---|---|---|
| **System Admin** | `admin` | `123456` | Toàn quyền cấu hình hệ thống, quản trị tài khoản, xem Audit Log |
| **Quản lý ca / Shop Owner** | `manage` | `123456` | Lập lịch ca tuần, duyệt giải trình, xem bảng điều khiển realtime qua TCP |
| **Nhân viên (Phục vụ)** | `user1` | `123456` | Xem lịch làm, điểm danh Geofencing GPS, nộp đơn giải trình |
| **Nhân viên (Pha chế)** | `user2` | `123456` | Xem lịch làm, điểm danh Geofencing GPS, nộp đơn giải trình |
| **Nhân viên (Thu ngân)** | `user3` | `123456` | Xem lịch làm, điểm danh Geofencing GPS, nộp đơn giải trình |

---

## 4. Kiểm Thử Tự Động & Đóng Gói

```powershell
# Kiểm tra định dạng và chuẩn mã nguồn
.\.venv\Scripts\python.exe -m ruff check server client admin scripts tests

# Chạy bộ kiểm thử unit/integration
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider

# Đóng gói portable độc lập
.\scripts\build_portable.ps1
```

Gói portable không cần cài đặt Python trên máy người dùng, nằm tại:
- `dist_portable\AttendanceServer`: Gói máy chủ chạy tại quán.
- `dist_portable\AttendanceClient`: Gói ứng dụng nhân viên.
- `dist_portable\AttendanceAdmin`: Gói ứng dụng quản lý ca / kế toán.
