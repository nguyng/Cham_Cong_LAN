# Kết quả kiểm thử — Hệ thống chấm công Hawa's Food Đà Nẵng

> **Dự án**: Xây dựng hệ thống quản lý và chấm công trực tuyến định vị Geofencing thời gian thực cho Quán Hawa's Food Đà Nẵng  
> **Người hướng dẫn khoa học**: TS. Đặng Hùng Vĩ — Nhóm: Huan rose và dong bon (Lớp 23CT1)  
> **Tài liệu tham chiếu**: [BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx](../BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx), [phan_tich_du_an_cham_cong.md](../phan_tich_du_an_cham_cong.md)  
> **Kế hoạch kiểm thử nghiệp vụ**: 16 ca kiểm thử then chốt (TC-01 đến TC-16 theo Mục 7.4 Báo cáo đồ án)

Ngày chạy: 12/11/2026 (Asia/Saigon).

## Cập nhật chuyển giao thức TCP (03/12/2026)

- Client/server trao đổi bằng TCP socket với header JSON có độ dài và payload văn bản/nhị phân; realtime dùng kết nối TCP dài hạn có xác thực.
- Server không có HTTP/HTTPS listener, WebSocket listener, web framework hoặc dịch vụ mạng tách rời.
- Suite hiện tại: **169 passed, 1 skipped**; Ruff và compileall đều đạt.
- Kiểm thử lỗi: lỗi không nghiêm trọng ở discovery/dọn dữ liệu/scheduler được ghi vào nhật ký Server
  mà không ngăn TCP tiếp tục chạy; lỗi handler TCP trả thông báo chung an toàn và kết nối vẫn xử lý
  được gói tiếp theo; lỗi gửi realtime không làm Client báo thất bại sau khi đơn nghỉ đã commit;
  lỗi bất ngờ của realtime Client được ghi log và tự thử kết nối lại.
- Kiểm thử runtime dùng database tạm: server khởi động, TCP health trả `ok`, UDP discovery quảng bá đúng cổng TCP; tiến trình được dừng và dữ liệu tạm được dọn sau kiểm tra.
- PyInstaller build smoke cho AttendanceServer, AttendanceClient và AttendanceAdmin đều thành công; runtime executable chưa được nghiệm thu. Các kết quả portable phía dưới là lịch sử trước lần chuyển giao thức.

## Kết quả lịch sử trước chuyển giao thức TCP

## Đã xác nhận

- Python 3.12.10, môi trường `.venv` riêng.
- Alembic migration chạy thành công đến revision `20261113_0006`; schema gồm các bảng nghiệp vụ, hồ sơ lương/OT nhân viên, tọa độ GPS, khoảng cách geofence lúc vào/ra và index phục vụ truy vấn/dọn dữ liệu định kỳ.
- `pytest`: **101 passed** (bao phủ trọn vẹn 16 ca kiểm thử nghiệp vụ then chốt TC-01 đến TC-16).
- `ruff`: **All checks passed** đối với mã mới.
- GPS Geofencing: kiểm thử cả hai nhánh tọa độ thật (Haversine $d \le 50\,\text{m}$) và dự phòng IP LAN Wi-Fi, geofence bán kính 50m và giới hạn sai số.
- PDF: font TrueType được xác nhận có đủ glyph tiếng Việt (`Đặng Nguyễn Trường`).
- Nghỉ phép: Client có nút Hủy đơn; handler TCP kiểm tra trạng thái, phạm vi nhân viên và hoàn quỹ phép.
- Excel: xuất bảng Client/Admin và báo cáo Server thành workbook `.xlsx` có tiêu đề, màu header,
  bộ lọc, dòng xen kẽ, định dạng tiền/phần trăm, trạng thái tô màu và thiết lập in ngang.
- PyInstaller tạo đủ:
  - `AttendanceServer.exe` — 13,450,113 bytes.
  - `AttendanceClient.exe` — 4,892,231 bytes.
  - `AttendanceAdmin.exe` — 4,892,243 bytes.

Phạm vi test tự động gồm xác thực đúng/sai, khóa sau đăng nhập sai, logout/thu hồi phiên, đổi mật khẩu, RBAC, bảo vệ Admin đang đăng nhập, thu hồi phiên khi đổi vai trò, lưu `last_seen_at`, giới hạn dữ liệu Manager theo phòng ban, Manager phê duyệt/thu hồi/xóa thiết bị đúng phạm vi, chặn vô hiệu hóa nhân viên hoặc thiết bị khi còn ca mở, quyền xóa chỉ dành cho Admin, lưu trữ và lọc danh mục, nhiều tài khoản dùng chung một máy, fingerprint kết hợp MachineGuid/ổ đĩa/mã cài đặt và không phụ thuộc MAC, kiểm tra/lưu GPS và khoảng cách geofence, từ chối vị trí ngoài bán kính hoặc sai số quá lớn, migration ràng buộc thiết bị cũ, kiểm tra thứ tự giờ điều chỉnh, chống yêu cầu điều chỉnh trùng, check-in/check-out theo múi giờ Việt Nam, idempotency, chống chấm công trùng, ca qua đêm, thiếu phân ca, phát hiện/duyệt/từ chối và tính tiền OT, yêu cầu/duyệt/hủy đơn nghỉ phép, hoàn quỹ phép giao năm, tính lương theo công, từ chối kỳ lương tương lai, Random Check gắn ca và tạo cảnh báo khi quá hạn, xác thực TCP realtime và từ chối token không hợp lệ, phân trang tự kẹp phạm vi, dọn dữ liệu hết hạn, đánh dấu thông báo, báo cáo, chống công thức Excel/markup PDF, ghi file nguyên tử, health check qua TCP, đóng khung gói tin văn bản/nhị phân, truyền tệp báo cáo, thông báo realtime và heartbeat, liệt kê/backup/restore SQLite, kiểm tra PRAGMA SQLite, từ chối URL MySQL, validation cấu hình, dữ liệu Client đang kết nối, dashboard quản trị, bảng sort vẫn chọn đúng bản ghi, GPS bất đồng bộ không dùng nested UI event loop, bộ nạp dữ liệu chạy lặp không nhân đôi và smoke test tạo đủ màn hình/widget PySide6.

- Bản portable đã được chạy trực tiếp từ `.exe` trên máy build:
  - `server.env` được tạo với cấu hình production và JWT secret ngẫu nhiên 64 ký tự; bản build từ chối khởi động nếu thiếu tệp cấu hình này thay vì dùng khóa mặc định.
  - Server tự migration database lên revision `20261113_0006`, lệnh `system.health` trả kết quả 200 qua TCP; Admin đọc 5/5 và Manager đọc 2/2 bản ghi đúng phạm vi có tọa độ GPS; lệnh bảng lương trả 5 nhân viên và tính OT đã duyệt.
  - Lệnh `AttendanceServer.exe bootstrap-admin` tạo đúng tài khoản vai trò ADMIN; mật khẩu lưu bằng Argon2 hash, không lưu plaintext.
  - Client và Admin vượt qua splash, mở màn hình đăng nhập và duy trì tiến trình trong Qt offscreen; PySide6, Qt Charts và Qt Positioning có trong gói. Kiểm thử UI ở `900×600` xác nhận mọi nút có icon, toolbar Admin nằm trong trang và cuộn ngang, CHECK-IN/CHECK-OUT không giao nhau, trang dài cuộn dọc và hàng/header bảng đủ chiều cao.
  - Luồng realtime TCP được hủy an toàn khi đăng xuất; kiểm thử xác nhận `QThread` và kết nối socket được đóng sạch.
  - Tài khoản Manager trong AttendanceClient chỉ nhận dữ liệu cá nhân qua `mine=true`; cùng tài khoản trong AttendanceAdmin vẫn có đúng phạm vi quản lý phòng ban.
  - Server portable hiển thị console có tiêu đề riêng, log khởi động và hướng dẫn `Ctrl+C`; kiểm thử dừng console đã đóng TCP socket đúng trình tự.

## Chưa được phép tuyên bố đã xác nhận cho bản TCP

- Kiểm thử tải dài hạn SQLite với số lượng Client và dữ liệu sản xuất thực tế.
- Windows Firewall với listener TCP và discovery UDP trên mạng doanh nghiệp thật.
- Hai hoặc nhiều máy Windows vật lý trong cùng LAN.
- Độ chính xác GPS thực tế trên từng máy Windows và chính sách quyền vị trí của doanh nghiệp.
- Trải nghiệm UI thủ công ở nhiều độ phân giải.
- Chạy tệp one-file `.exe` trên máy đích. Máy xây dựng hiện tại chặn bootloader one-file tạo cấu trúc thư mục tự giải nén, nhưng bản portable không cần tự giải nén đã vượt qua runtime smoke đầy đủ.

Các mục trên tiếp tục để **Pending** trong checklist cho đến khi có đúng hạ tầng nghiệm thu.
