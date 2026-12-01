# Hệ thống quản lý và chấm công trực tuyến định vị Geofencing thời gian thực — Quán Hawa's Food Đà Nẵng

> **Học phần**: Mạng máy tính / Lập trình mạng — Khoa Công Nghệ Thông Tin, Trường Đại học Kiến Trúc Đà Nẵng  
> **Người hướng dẫn khoa học**: TS. Đặng Hùng Vĩ  
> **Đơn vị ứng dụng thực tế**: Quán Hawa's Food Đà Nẵng  
> **Lớp**: 23CT1 — **Khóa**: 2023  
> **Thành viên nhóm**:
> 1. Ngô Đức An (Trưởng nhóm - MSSV: 114534) - Phân hệ MOD-01 & An ninh mạng
> 2. Nguyễn Văn Nguyên (Thành viên - MSSV: 115201) - Phân hệ MOD-02 & CSDL ERD
> 3. Trần Đức Trí (Thành viên - MSSV: 114889) - Phân hệ MOD-03 & Thuật toán xếp ca
> 4. Nguyễn Ngọc Thương (Thành viên - MSSV: 115042) - Phân hệ MOD-05 & Đối soát Excel
> 5. Vũ Huy Hoàng (Thành viên - MSSV: 114776) - Phân hệ MOD-04 & Geofencing / WebSocket
>
> **Tài liệu tham chiếu chính thức**:
> - Báo cáo phân tích hệ thống chi tiết: `BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx` và [phan_tich_du_an_cham_cong.md](phan_tich_du_an_cham_cong.md)
> - Đặc tả 5 phân hệ kỹ thuật: [Module_ChamCong_LAN.md](Module_ChamCong_LAN.md)
> - 13 trang sơ đồ kỹ thuật Draw.io: `HAWAS_FOOD_HOAN_CHINH_13_TRANG.drawio`

Hệ thống chấm công trực tuyến gồm Server FastAPI, ứng dụng nhân viên và
ứng dụng quản lý PySide6 (kèm giao diện Web Mobile chấm công). Dữ liệu được lưu tập trung bằng SQLite trên máy
Server; Client không truy cập trực tiếp database. Bán kính Geofencing chuẩn $R = 50\,\text{m}$ (Haversine), phát hiện và thông báo tức thời qua WebSocket (< 100ms).

## Chạy nhanh từ mã nguồn

Mở PowerShell tại thư mục `Cham_Cong_LAN`. Nếu đây là lần chạy đầu tiên, cài môi trường bằng:

```powershell
.\scripts\setup.ps1
```

Sau đó dán nguyên khối lệnh dưới đây để mở ba cửa sổ terminal riêng cho Server, Admin và User:

```powershell
if (-not (Test-Path '.\.venv\Scripts\python.exe') -or -not (Test-Path '.\server\.env')) {
    .\scripts\setup.ps1
}

$root = (Resolve-Path '.').Path
$python = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$safeRoot = $root.Replace("'", "''")
$safePython = $python.Replace("'", "''")

$serverCommand = "Set-Location -LiteralPath '$safeRoot'; & '$safePython' server_launcher.py"
$server = Start-Process powershell.exe -PassThru -ArgumentList @('-NoProfile', '-Command', $serverCommand)

$ready = $false
for ($attempt = 1; $attempt -le 30; $attempt++) {
    if ($server.HasExited) { throw 'Server đã dừng trước khi khởi động xong. Hãy xem lỗi trong cửa sổ Server.' }
    try {
        Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/health' -TimeoutSec 1 | Out-Null
        $ready = $true
        break
    } catch {
        Start-Sleep -Milliseconds 500
        $server.Refresh()
    }
}
if (-not $ready) { throw 'Server không sẵn sàng sau 15 giây. Hãy xem lỗi trong cửa sổ Server.' }

$adminCommand = "Set-Location -LiteralPath '$safeRoot'; & '$safePython' admin_launcher.py"
$userCommand = "Set-Location -LiteralPath '$safeRoot'; & '$safePython' client_launcher.py"
Start-Process powershell.exe -ArgumentList @('-NoProfile', '-Command', $adminCommand)
Start-Process powershell.exe -ArgumentList @('-NoProfile', '-Command', $userCommand)
```

Không dùng `python -m app.main` trong PowerShell con. `client_launcher.py` tự thiết lập đúng đường dẫn module và luôn mở cổng đăng nhập User; `admin_launcher.py` mở cổng Admin/Manager.

Dừng khẩn cấp các tiến trình Python của riêng dự án khi cần:

```powershell
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -in @('python.exe', 'pythonw.exe') -and
    $_.CommandLine -match 'server_launcher|admin_launcher|client_launcher'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```

## Tài khoản mẫu

| Vai trò | Tài khoản | Mật khẩu |
|---|---|---|
| Admin | `admin` | `123456` |
| Manager | `manage` | `123456` |
| Nhân viên | `user1`, `user2`, `user3` | `123456` |

- `AttendanceClient`: cổng nhân viên. Tài khoản `manage` đăng nhập tại đây
  chỉ thấy dữ liệu cá nhân.
- `AttendanceAdmin`: cổng quản lý. Admin quản lý toàn hệ thống; Manager
  chỉ quản lý nhân viên thuộc phòng ban của mình.
- Admin có quyền xóa dữ liệu quản trị. Manager được phê duyệt, thu hồi và loại bỏ
  thiết bị cũ trong phạm vi phòng ban.

## Phê duyệt thiết bị

Lần đầu nhân viên đăng nhập trên một máy, thiết bị sẽ ở trạng thái
chờ duyệt và chưa thể chấm công.

1. Mở `AttendanceAdmin.exe` và đăng nhập Admin hoặc Manager.
2. Chọn chức năng riêng **Phê duyệt thiết bị** trên thanh điều hướng.
3. Chọn đúng nhân viên/tên máy, sau đó nhấn **Phê duyệt**.
4. Quay lại Client và chấm công lại.

## Chức năng chính

- Check-in/check-out theo thời gian Server, thiết bị đã phê duyệt, geofencing và tọa độ GPS từ Windows; máy
  không có cảm biến GPS có thể dùng địa chỉ IP LAN nội bộ khi cờ dự phòng được bật.
- Admin/Manager xem riêng vĩ độ, kinh độ và sai số GPS lúc vào/ra trong **Quản lý chấm công**;
  Manager chỉ xem nhân viên thuộc phòng ban của mình.
- Lịch làm việc, lịch sử chấm công và yêu cầu điều chỉnh.
- Nghỉ phép, quỹ phép, phân ca và duyệt yêu cầu; nhân viên có nút **Hủy đơn** đối với đơn đang chờ
  hoặc đơn đã duyệt nhưng chưa bắt đầu.
- Random Check, cảnh báo và thông báo WebSocket.
- Cảnh báo lỗi rõ ràng cho lỗi nhập liệu, phân quyền, mạng LAN, timeout, cấu hình và lỗi Server.
- Một nút Làm mới để đặt lại bộ lọc, phân trang và tải lại dữ liệu; hỗ trợ xuất Excel có
  tiêu đề, màu sắc, bộ lọc, dòng xen kẽ và định dạng in đẹp; dòng đang chọn được làm nổi bật.
- Design system nhất quán: font Segoe UI dễ đọc, icon native rõ nét trên mọi nút, thanh công cụ
  cuộn ngang khi thiếu chỗ, bảng tự căn cột/hàng và giữ nguyên nội dung đầy đủ trong tooltip;
  Indigo cho nhân viên, Teal cho quản trị, thẻ bo góc và hiệu ứng chuyển trang nhẹ.
- Quản lý nhân viên, phòng ban, chức vụ, ca làm và tài khoản.
- Bảng lương tháng/năm cho Admin và Manager: tổng thực nhận, lương theo ngày công,
  thưởng chuyên cần, duyệt và tính tiền làm thêm giờ, biểu đồ màu, bảng chi tiết và xuất Excel. Manager chỉ xem/cập nhật
  nhân viên trong phòng ban của mình.
- Báo cáo Excel/PDF dùng font TrueType Unicode để hiển thị đúng tiếng Việt, sao lưu và khôi phục SQLite.
- Phân trang, nhật ký kiểm toán và tự dọn phiên dữ liệu cũ.

## Bật vị trí GPS trên Windows

Trước khi chấm công, mở **Settings → Privacy & security → Location**, bật **Location services**
và quyền vị trí cho ứng dụng desktop. Khi nhấn CHECK-IN/CHECK-OUT, Client sẽ hiển thị tọa độ
đang gửi. Nếu máy không có cảm biến GPS, Client chuyển sang xác minh bằng IP nội bộ khi cả hai cờ
sau được bật:

- Client `config.json`: `"allow_lan_ip_location_fallback": true`.
- Server `server/.env` (hoặc `server.env` khi dùng bản portable): `ALLOW_LAN_IP_LOCATION_FALLBACK=true`.

Server vẫn kiểm tra IP thuộc `ALLOWED_NETWORKS`, thiết bị đã được phê duyệt và lưu nguồn vị trí
`LAN_IP_FALLBACK` trong kết quả nghiệp vụ. Đặt một trong hai cờ thành `false` để bắt buộc GPS.

Để chỉ cho phép chấm công trong phạm vi Quán Hawa's Food Đà Nẵng, cấu hình `server/.env` (hoặc `server.env` nếu chạy bản portable) rồi khởi động lại Server:

```env
GEOFENCING_ENABLED=true
COMPANY_LATITUDE=16.0678
COMPANY_LONGITUDE=108.2208
GEOFENCE_RADIUS_METERS=50
GEOFENCE_MAX_ACCURACY_METERS=100
```

Khi bật geofencing, Server tự tính khoảng cách theo giải thuật Haversine, từ chối GPS vượt bán kính $50\,\text{m}$ hoặc
có sai số quá lớn và lưu khoảng cách tại thời điểm check-in/check-out. Muốn tuyệt đối bắt buộc GPS,
đặt thêm `ALLOW_LAN_IP_LOCATION_FALLBACK=false`.

## Cách tính lương và thưởng chuyên cần

Trong `AttendanceAdmin`, chọn **Lương & chuyên cần**, chọn kỳ lương rồi cập nhật
**Lương cơ bản/tháng**, **Thưởng chuyên cần/tháng** và **Hệ số làm thêm** cho từng nhân viên.

- Lương theo công = lương tháng × ngày được tính công / ngày đã phân ca.
- Ngày chấm công và ngày phép hưởng lương đều được tính công.
- Thời gian checkout sau giờ kết thúc ca được đưa vào **Duyệt làm thêm giờ**. Chỉ số phút được
  Admin/Manager duyệt mới được tính vào tiền làm thêm và tổng thực nhận.
- Thưởng chuyên cần được cộng khi nhân viên đủ công trong tháng và không đi muộn,
  về sớm hoặc có bản ghi chấm công bất thường.
- Tháng hiện tại chỉ tính đến ngày hôm nay; ngày phân ca trong tương lai không bị
  xem là thiếu công.

## Chạy từ mã nguồn

Yêu cầu Windows 10/11 và Python 3.12 (hoặc Python 3.13).

```powershell
.\scripts\setup.ps1
.\scripts\run_server.ps1
```

`setup.ps1` tự tạo `server/.env` cùng JWT secret ngẫu nhiên ở lần chạy đầu và không ghi đè
cấu hình hiện có. Không chép nguyên giá trị `CHANGE_...` trong file mẫu vào môi trường chạy.

Mở giao diện Nhân viên (Client) trong PowerShell khác:

```powershell
.\.venv\Scripts\python.exe client_launcher.py
```

Mở giao diện Quản lý / Admin:

```powershell
.\.venv\Scripts\python.exe admin_launcher.py
```

API mặc định: `http://127.0.0.1:8000`; OpenAPI: `http://127.0.0.1:8000/docs`.

Khi chạy cả ba luồng trên cùng một máy, Client và Admin sẽ tự thoát sau vài giây nếu cửa sổ
Server đã đóng. Cơ chế này chỉ áp dụng khi `server_url` trỏ về localhost, tên máy hoặc một IP LAN
của chính máy đang chạy; Client trên máy khác vẫn giữ mở khi kết nối LAN bị gián đoạn.

## Chạy trong mạng LAN

1. Đặt IP tĩnh cho máy Server.
2. Mở cổng TCP `8000` và UDP `37020` trên Firewall.
3. Sửa `config.json` của Client/Admin, ví dụ:

```json
{
  "server_url": "http://192.168.1.100:8000",
  "verify_tls": false,
  "allow_lan_ip_location_fallback": true,
  "discovery_port": 37020,
  "request_timeout_seconds": 10
}
```

Khi sao chép bản portable sang máy khác, phải sao chép cả thư mục, không
chỉ sao chép file `.exe`.

## Kiểm thử và đóng gói

```powershell
.\.venv\Scripts\python.exe -m ruff check server client admin scripts tests
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
.\scripts\build_portable.ps1
```

Trạng thái hiện tại: **101 kiểm thử đạt**, Ruff không phát hiện lỗi.

## Thư mục quan trọng

```text
server/          API, model, migration và nghiệp vụ
client/          Giao diện Client/Admin
scripts/         Cài đặt, chạy, seed và build
tests/           Kiểm thử tự động
docs/            Tài liệu chi tiết
dist_portable/   Ba gói portable, không commit lên Git
```

Các tệp lớn đã được tổ chức chuẩn theo mô hình **Client–Server kết hợp MVC (Model – View – Controller)** và tách rõ theo 5 phân hệ để dễ bảo trì và trình bày đồ án:

- **Server MVC (`server/app/`)**:
  - `server/app/models/entities.py` & `server/app/schemas/api.py`: Tầng **Model & Schema** (22 thực thể ORM SQLAlchemy & Pydantic DTO).
  - `server/app/services/`: Tầng **Model Service (Nghiệp vụ & Truy xuất CSDL)** tách riêng theo domain: `auth_service.py`, `organization_service.py`, `attendance.py`, `geofencing.py`, `payroll.py`, `reporting.py`, `security_service.py`, `system_admin_service.py`, `discovery.py`, `backup.py`.
  - `server/app/controllers/` & `server/app/api/routes/`: Tầng **Controller (Điều phối HTTP/WebSocket Request)**: `auth_controller.py`, `organization_controller.py`, `attendance_controller.py`, `leave_controller.py`, `security_controller.py`, `admin_reporting_controller.py`.
  - `server/app/api/application.py`: Khởi tạo FastAPI, lifecycle và ghép router từ các MVC Controller.
- **Client/Admin MVC (`client/app/`)**:
  - `client/app/models/client_state.py` & `client/app/ui/catalog.py`: Tầng **Client Model** (cấu trúc trang, ánh xạ endpoint, trạng thái và định dạng dữ liệu).
  - `client/app/views/` & `client/app/ui/`: Tầng **View (Giao diện PySide6)**: `dashboard_view.py`, `main_window.py`, `login.py`, `dialogs.py`, `payroll_ui.py`, `style.py`.
  - `client/app/controllers/`: Tầng **Client Controller (Xử lý sự kiện UI & Gọi API/WebSocket)**: `attendance_controller.py`, `organization_controller.py`, `leave_controller.py`, `security_admin_controller.py`, `reporting_payroll_controller.py`.

Không commit `server/.env`, `client/config.json`, database SQLite hoặc bản sao
lưu. Không xóa `dist_portable/AttendanceServer/data` nếu còn dữ liệu cần giữ.

Tài liệu triển khai chi tiết: [docs/DEPLOYMENT_WINDOWS_LAN.md](docs/DEPLOYMENT_WINDOWS_LAN.md).
