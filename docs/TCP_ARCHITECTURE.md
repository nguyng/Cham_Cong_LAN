# Kiến Trúc TCP — Hệ Thống Chấm Công Hawa's Food Đà Nẵng

> **Dự án**: Xây dựng hệ thống quản lý và chấm công trực tuyến định vị Geofencing thời gian thực cho Quán Hawa's Food Đà Nẵng  
> **Người hướng dẫn khoa học**: TS. Đặng Hùng Vĩ — Nhóm: Huan rose và dong bon (Lớp 23CT1)  
> **Tài liệu tham chiếu**: [BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx](../BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx), [phan_tich_du_an_cham_cong.md](../phan_tich_du_an_cham_cong.md), [Module_ChamCong_LAN.md](../Module_ChamCong_LAN.md)

---

## 1. Mô Hình Kiến Trúc Tổng Thể

```text
       ┌─────────────────────────────────────────────────────────┐
       │          AttendanceClient / Admin (PySide6)             │
       └────────────────────────────┬────────────────────────────┘
                                    │ TCP socket: JSON frames + binary payloads
                                    │ UDP discovery (địa chỉ TCP server)
                                    ▼
       ┌─────────────────────────────────────────────────────────┐
       │          AttendanceServer (TCP listener - Cổng 8000)    │
       ├─────────────────────────────────────────────────────────┤
       │ ├── MOD-01: Quản trị & Bảo mật hệ thống (JWT, RBAC)     │
       │ ├── MOD-02: Cấu hình Quán & Geofencing (Tọa độ, Wi-Fi)  │
       │ ├── MOD-03: Quản lý Ca làm & Phân ca (Chống trùng ca)   │
       │ ├── MOD-04: Điểm danh Geofencing (Haversine <= 50m)     │
       │ └── MOD-05: Giải trình sai lệch & Khóa sổ Excel         │
       └────────────────────────────┬────────────────────────────┘
                                    │ SQLAlchemy 2.0 + ACID Transactions
                                    ▼
       ┌─────────────────────────────────────────────────────────┐
       │   SQLite Database Cục Bộ (WAL Mode + Foreign Keys)      │
       │   Đường dẫn: server/data/attendance.db                  │
       └─────────────────────────────────────────────────────────┘
```

---

## 2. Danh Sách 5 Thực Thể Cốt Lõi & 8 Bảng CSDL

Hệ thống quản lý thông tin qua 5 thực thể chính (Entities) và 8 bảng CSDL vật lý:

| Thực thể | Bảng CSDL | Mô tả nghiệp vụ |
|---|---|---|
| **ENT-01** | `users` | Hồ sơ nhân sự, tài khoản, mật khẩu băm Argon2, 5 vai trò RBAC |
| **ENT-02** | `shop_locations`, `shop_wifis` | Toạ độ định vị Geofencing ($R = 50\,\text{m}$) và danh mục IP Wi-Fi nội bộ quán |
| **ENT-03** | `shifts` | Danh mục ca làm việc (CA1 Sáng, CA2 Chiều, CA3 Tối, CAGAY Ca gãy) |
| **ENT-04** | `schedules` | Kế hoạch làm việc được phân bổ theo ngày cho từng nhân viên |
| **ENT-05** | `attendances`, `attendance_requests` | Kết quả điểm danh thực tế (giờ vào/ra, khoảng cách, cờ `is_locked`) và đơn giải trình |
| *Hệ thống* | `audit_logs` | Nhật ký an toàn mạng, ghi vết truy cập và thay đổi nhạy cảm |

---

## 3. Giao Thức Socket Ứng Dụng

Server chỉ mở TCP listener trên địa chỉ/cổng cấu hình và hiển thị địa chỉ socket trong dashboard.
Mỗi gói gồm độ dài header 4 byte (big-endian), header JSON có trường `payload_length`, rồi đến
payload đúng độ dài đó. Lệnh nghiệp vụ được định danh bằng mã như `auth.login`,
`attendance.check_in` hoặc `reports.attendance_xlsx`; tham số và thông tin xác thực nằm trong
header, payload chứa JSON UTF-8 hoặc dữ liệu tệp nhị phân. Server gọi handler nghiệp vụ trực tiếp, trả kết quả và payload tương ứng trên socket; không dựng
HTTP request hay chạy web framework.
Kích thước header tối đa 1 MiB, payload tối đa 64 MiB. Kênh thông báo realtime là kết nối TCP
dài hạn, được xác thực bằng phiên đăng nhập hiện có. UDP chỉ phục vụ broadcast discovery.
Không có HTTP/HTTPS listener, WebSocket listener hoặc dịch vụ mạng tách rời; Server là ứng dụng
Python đơn khối.

Client desktop giữ một adapter cục bộ để giao diện hiện có gọi các nghiệp vụ theo thao tác,
nhưng trên đường truyền chỉ gửi mã lệnh TCP, đối số và credential; không gửi URL hay HTTP method.
Socket dispatcher gọi trực tiếp hàm handler nghiệp vụ qua bộ đăng ký lệnh trong tiến trình.
Danh mục thao tác chỉ liên kết command ID với handler, không tạo endpoint hay dịch vụ web.

Ví dụ header của lệnh chấm công:

```json
{
  "kind": "command",
  "command": "system.health",
  "arguments": {"path": {}, "query": {}},
  "credentials": {"token": null},
  "payload_length": 0
}
```

Lệnh cần dữ liệu gửi JSON UTF-8 trong payload; các lệnh trả tệp gửi dữ liệu nhị phân nguyên trạng
trong payload phản hồi.

### 3.1. Nghiệp vụ MOD-01: Xác thực & Quản trị
Gói lệnh hỗ trợ đăng nhập/đăng xuất, quản lý nhân sự, vai trò, thiết bị, phân quyền,
kiểm toán và cài đặt hệ thống.

### 3.2. Nghiệp vụ MOD-02: Cấu hình Quán & Geofencing
Các lệnh cấu hình vị trí quán, bán kính geofence và xem địa chỉ IP của máy trạm đang
duy trì kết nối realtime.

### 3.3. Nghiệp vụ MOD-03: Quản lý Ca làm & Phân ca
Các lệnh quản lý ca, phân lịch theo ngày/tuần và kiểm tra xung đột lịch làm.

### 3.4. Nghiệp vụ MOD-04: Điểm danh Geofencing & Realtime TCP
Gói lệnh chấm công vào/ra được thẩm định theo lịch, thiết bị, GPS/IP và quyền người dùng.
Kết quả và thông báo quản lý được gửi qua các gói tin trên kết nối TCP dài hạn.

### 3.5. Nghiệp vụ MOD-05: Giải trình, Khóa sổ & Báo cáo
Các lệnh xử lý giải trình, nghỉ phép, làm thêm, lương, báo cáo, sao lưu/khôi phục.
Tệp Excel/PDF được trả nguyên dạng nhị phân trong payload của gói tin TCP.

---

## 4. Cơ Chế Thẩm Định Toạ Độ Geofencing (Haversine)

Công thức tính khoảng cách hình cầu Haversine chạy hoàn toàn tại Server:
$$\Delta\phi = \phi_2 - \phi_1, \quad \Delta\lambda = \lambda_2 - \lambda_1$$
$$a = \sin^2\left(\frac{\Delta\phi}{2}\right) + \cos(\phi_1) \cdot \cos(\phi_2) \cdot \sin^2\left(\frac{\Delta\lambda}{2}\right)$$
$$c = 2 \cdot \text{atan2}\left(\sqrt{a}, \sqrt{1-a}\right)$$
$$d = R \cdot c \quad (\text{với } R = 6.371.000\,\text{m})$$

- Nếu $d \le 50\,\text{m}$: Bản ghi chấm công hợp lệ $\rightarrow$ ghi nhận vào CSDL và broadcast qua TCP socket.
- Nếu $d > 50\,\text{m}$: Server từ chối ghi nhận và gửi thông báo lỗi kèm khoảng cách thực tế đang cách quán.
- Khi không có GPS: Hệ thống kích hoạt cơ chế dự phòng kiểm tra IP Client phải thuộc mạng Wi-Fi nội bộ của quán (`ALLOW_LAN_IP_LOCATION_FALLBACK`).

---

## 5. An Toàn Dữ Liệu SQLite & Toàn Vẹn Kiểm Toán

1. **Khóa sổ kỳ công (`is_locked = TRUE`)**: Sau khi kết thúc kỳ tháng và kiểm toán xong, dữ liệu điểm danh được đóng băng, chuyển sang chế độ chỉ đọc.
2. **SQLite WAL Mode**: Tệp CSDL nằm cục bộ trên máy chủ Server, bật `PRAGMA journal_mode=WAL;` và `PRAGMA foreign_keys=ON;` phục vụ đồng thời nhiều Client mà không gây khóa chết (Deadlock).
3. **Idempotency Key**: Mọi request check-in/out gửi lên đều có khóa định danh duy nhất chống nhân đôi bản ghi khi mạng chập chờn.
