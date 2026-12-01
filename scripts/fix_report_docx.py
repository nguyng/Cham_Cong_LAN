"""
Script tự động quét, làm sạch định dạng Markdown/LaTeX và đồng bộ nội dung
kiến trúc Client–Server MVC cho báo cáo đồ án:
BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx
"""

from __future__ import annotations

import copy
import pathlib
import re
from docx import Document
from docx.oxml.ns import qn

DOCX_PATH = pathlib.Path(__file__).resolve().parents[1] / "BAO_CAO_DO_AN_HAWAS_FOOD_13_SO_DO_HOAN_CHINH.docx"

# 1. Bảng ánh xạ toàn bộ biểu thức LaTeX $...$ sang ký hiệu Toán học Unicode chuẩn
LATEX_REPLACEMENTS: list[tuple[str, str]] = [
    (r"$lat = 16.054410, lng = 108.219800$", "lat = 16.067805, lng = 108.220803"),
    (r"$lat_0 = 16.054407, lng_0 = 108.219803$", "lat₀ = 16.067800, lng₀ = 108.220800"),
    (r"$0.45\,\text{m} \le 50\,\text{m}$", "0,64 m ≤ 50 m"),
    (r"$t_{checkin} \le t_{start} + 5\,\text{phút}$", "t_checkin ≤ t_start + late_grace_minutes"),
    (r"$t_{checkin} > t_{start} + 5\,\text{phút}$", "t_checkin > t_start + late_grace_minutes"),
    (r"$t_{checkout} \ge t_{end}$", "t_checkout ≥ t_end − early_grace_minutes"),
    (r"$t_{checkout} < t_{end}$", "t_checkout < t_end − early_grace_minutes"),
    (r"$t > t_{end}$", "t > t_end"),
    (r"$d \le 50\,\text{m}$", "d ≤ 50 m"),
    (r"$d > 50\,\text{m}$", "d > 50 m"),
    (r"$R = 50\,\text{m}$", "R = 50 m"),
    (r"$50\,\text{m}$", "50 m"),
    (r"$50m$", "50 m"),
    (r"$8\,\text{m}$", "8 m"),
    (r"$< 15\,\text{m}$", "< 15 m"),
    (r"$< 1\,\text{m}$", "< 1 m"),
    (r"$> 30\,\text{m}$", "> 100 m"),
    (r"$\le 500\,\text{ms}$", "≤ 500 ms"),
    (r"$\le 100\,\text{ms}$", "≤ 100 ms"),
    (r"$\ge 99.5\%$", "≥ 99,5%"),
    (r"$\rightarrow$", "→"),
    (r"$N:M$", "N : M"),
    (r"$(lat, lng, accuracy)$", "(lat, lng, accuracy)"),
    (r"$(lat, lng)$", "(lat, lng)"),
    (r"$lat, lng$", "lat, lng"),
    (r"$accuracy$", "accuracy"),
    (r"$d$", "d"),
    (r"$m$", "m"),
]

# 2. Thay thế cụm từ đồng bộ kiến trúc Client–Server MVC, Argon2, PostgreSQL & loại bỏ mâu thuẫn
TEXT_REPLACEMENTS: list[tuple[str, str]] = [
    # Xóa tên nhóm khỏi toàn bộ lời văn trong các chương
    (
        "5 thành viên trong nhóm 'Huan rose và dong bon' (Lớp 23CT1)",
        "5 thành viên thực hiện đồ án (Lớp 23CT1)",
    ),
    (
        "do nhóm “Huan rose và dong bon” (Lớp 23CT1) thực hiện",
        "do nhóm sinh viên Lớp 23CT1 thực hiện",
    ),
    (
        'do nhóm "Huan rose và dong bon" (Lớp 23CT1) thực hiện',
        "do nhóm sinh viên Lớp 23CT1 thực hiện",
    ),
    ("Huan rose và dong bon", "Nhóm thực hiện Lớp 23CT1"),
    # Chuẩn hóa mô hình Client–Server MVC ở Lời mở đầu & Chương 1–3
    (
        "Đề tài được xây dựng theo kiến trúc Mạng máy tính Client – Server hiện đại:",
        "Đề tài được thiết kế và hiện thực hóa theo kiến trúc mạng Client – Server kết hợp mô hình MVC (Model – View – Controller) đồng bộ ở cả hai phía máy trạm và máy chủ:",
    ),
    (
        "Phía Client (Thiết bị di động của nhân viên & Trình duyệt máy tính của quản lý):",
        "Phía Client (Ứng dụng Desktop PySide6 theo mô hình MVC — AttendanceClient & AttendanceAdmin):",
    ),
    (
        "Ứng dụng Web Mobile cho phép nhân viên sử dụng chính chiếc điện thoại cá nhân có kết nối Internet để thực hiện thao tác điểm danh nhanh chóng thông qua trích xuất toạ độ định vị toàn cầu (GPS API) và gửi yêu cầu xác thực qua giao thức bảo mật HTTPS.",
        "Tách biệt rõ 3 tầng Models – Views – Controllers trên nền tảng PySide6 (Qt6), cho phép máy trạm tự động khám phá máy chủ LAN qua giao thức UDP Broadcast (cổng 37020), trích xuất tọa độ định vị bất đồng bộ qua dịch vụ vị trí hệ điều hành (QtPositioning / Windows Location Services kèm cơ chế dự phòng xác thực dải IP LAN) và gửi yêu cầu qua giao thức HTTP/HTTPS.",
    ),
    (
        "màn hình giám sát của Quản lý ca mà không cần tải lại trang.",
        "giao diện Trung tâm điều hành (AttendanceAdmin) của Quản lý ca mà không cần làm mới thủ công.",
    ),
    (
        "Hệ thống Client – Server trực tuyến (Web Mobile & Dashboard)",
        "Hệ thống phân tán Client – Server trên mạng LAN áp dụng mô hình kiến trúc MVC (FastAPI Server & PySide6 Desktop Client/Admin)",
    ),
    # Sửa câu Out-of-Scope tự mâu thuẫn với phân hệ Tính lương ở Mục 1.3
    (
        "tuyệt đối không bao gồm: tính toán lương/thưởng tiền mặt, quản lý thực đơn món ăn",
        "tập trung sâu vào nghiệp vụ điểm danh định vị, phân ca, nghỉ phép, duyệt tăng ca (OT) và tổng hợp bảng lương chuyên cần; không bao gồm các nghiệp vụ bán hàng F&B như: quản lý thực đơn món ăn",
    ),
    (
        "Hệ thống chỉ tập trung 100% vào nghiệp vụ điểm danh và thời gian làm việc.",
        "Hệ thống tập trung 100% vào bài toán lập trình mạng Client–Server MVC cho quản lý thời gian làm việc, chấm công và đối soát công lương.",
    ),
    # Đồng bộ Argon2 thay cho bcrypt cũ ở nửa đầu báo cáo
    ("mã hóa mật khẩu bcrypt", "mã hóa mật khẩu Argon2id (pwdlib)"),
    ("kiểm tra hash bcrypt", "kiểm tra băm mật khẩu Argon2id"),
    ("mật khẩu băm bcrypt", "mật khẩu băm Argon2id"),
    ("Chuỗi băm bcrypt (Salt Rounds = 10)", "Chuỗi băm mật khẩu một chiều Argon2id (pwdlib)"),
    ("Argon2/bcrypt", "Argon2id (pwdlib)"),
    # Đồng bộ nền tảng Client PySide6 MVC thay cho Web Mobile / Safari / 4G / LocalStorage / F5
    (
        "công bố lịch ca xuống điện thoại nhân viên.",
        "đồng bộ lịch ca xuống ứng dụng AttendanceClient của nhân viên.",
    ),
    (
        "Lấy toạ độ HTML5 Geolocation phía Client;",
        "Thu thập toạ độ GPS bất đồng bộ (QtPositioning / LAN IP Fallback) phía Client;",
    ),
    (
        "Cho phép gửi đơn giải trình khi quên bấm công (kèm ảnh minh chứng); Quản lý phê duyệt; khóa sổ công kỳ tháng chống sửa đổi; trích xuất báo cáo chấm công định dạng Excel (.xlsx).",
        "Cho phép gửi yêu cầu điều chỉnh công khi quên bấm giờ; Quản lý/Admin phê duyệt điều chỉnh & tăng ca (OT); tính bảng lương chuyên cần và kết xuất báo cáo Excel (.xlsx) / PDF Unicode.",
    ),
    (
        "Ràng buộc toàn vẹn `is_locked = TRUE` chống gian lận lịch sử",
        "Giao dịch ACID, khóa chống gửi trùng Idempotency Key & lưu vết kiểm toán AuditLog bất biến",
    ),
    (
        "Nhân viên chỉ thấy lịch của mình; Quản lý xem toàn ca; Chủ quán xem toàn bộ.",
        "Phân quyền 3 vai trò (EMPLOYEE, MANAGER, ADMIN): Nhân viên xem dữ liệu cá nhân; Manager quản lý phạm vi phòng ban; Admin quản trị toàn hệ thống.",
    ),
    (
        "Cho phép Chủ quán ghim vị trí cửa hàng trên bản đồ số, lưu toạ độ Latitude/Longitude và cài đặt bán kính cho phép chấm công (R = 50 m).",
        "Cho phép Quản trị viên thiết lập toạ độ tâm quán (COMPANY_LATITUDE, COMPANY_LONGITUDE) và bán kính vùng Geofencing cho phép chấm công (R = 50 m).",
    ),
    (
        'Chuyển trạng thái lịch từ "Bản nháp" sang "Chính thức". Đẩy thông báo tức thời tới màn hình điện thoại của toàn thể nhân viên.',
        "Lưu lịch phân ca theo dải ngày/thứ trong tuần vào CSDL và đồng bộ tức thời xuống màn hình Lịch làm việc trên ứng dụng AttendanceClient của nhân viên.",
    ),
    (
        "Client Web Mobile kích hoạt  navigator.geolocation.getCurrentPosition() , lấy toạ độ lat, lng và bán kính sai số accuracy. Chặn nếu sai số > 100 m.",
        "Ứng dụng AttendanceClient kích hoạt mô-đun LocationRequest (QtPositioning) lấy toạ độ (latitude, longitude) và sai số (location_accuracy_meters); từ chối HTTP 422 nếu vượt ngưỡng sai số cho phép.",
    ),
    (
        "Trang web quản lý lắng nghe sự kiện WebSocket, tự động cập nhật màu sắc trạng thái của nhân viên từ Xám (Chưa đến) sang Xanh (Đang làm việc) mà không cần F5.",
        "Giao diện Trung tâm điều hành (AttendanceAdmin) lắng nghe sự kiện trên luồng RealtimeThread WebSocket, tự động cập nhật số liệu nhân sự đang trực và cảnh báo tức thời mà không cần bấm Làm mới.",
    ),
    (
        "Nếu nhân viên quên bấm công hoặc GPS bị lỗi thiết bị, cho phép làm đơn giải trình: nhập giờ vào/ra thực tế, lý do và đính kèm đường dẫn ảnh bằng chứng.",
        "Nếu nhân viên quên bấm công hoặc gặp sự cố thiết bị, cho phép gửi yêu cầu điều chỉnh công (AttendanceAdjustment): nhập giờ vào/ra đề xuất và lý do chi tiết chờ Quản lý xét duyệt.",
    ),
    (
        "Vào ngày cuối tháng, Quản lý/Chủ quán thực hiện lệnh chốt công: Cập nhật cờ  is_locked = TRUE  trên toàn bộ bản ghi của tháng. Khóa toàn bộ quyền sửa đổi.",
        "Cuối kỳ tháng, Quản lý/Admin rà soát duyệt hết các đơn điều chỉnh & tăng ca (OT), tổng hợp bảng lương chuyên cần tháng theo giao dịch ACID và lưu vết kiểm toán AuditLog.",
    ),
    ("Khóa sổ điểm danh kỳ tháng", "Đối soát chốt công & Duyệt tăng ca kỳ tháng"),
    (
        "Đo lường bằng Postman / JMeter với 50 requests đồng thời qua mạng 4G.",
        "Đo lường bằng bộ kiểm thử tự động pytest / httpx với các truy vấn đồng thời qua mạng nội bộ LAN.",
    ),
    (
        "không phụ thuộc vào giờ cài đặt trên điện thoại người dùng.",
        "không phụ thuộc vào đồng hồ hệ thống trên máy trạm Client của người dùng.",
    ),
    (
        "Chỉnh giờ trên điện thoại chạy trước 2 tiếng → Giờ ghi nhận trong CSDL vẫn là giờ chuẩn máy chủ.",
        "Chỉnh đồng hồ Windows trên máy Client lệch 2 tiếng → Giờ ghi nhận trong CSDL vẫn là giờ chuẩn UTC của máy chủ.",
    ),
    (
        "Giao diện Web hiển thị mượt mà, co giãn tự nhiên trên màn hình smartphone (iOS Safari, Android Chrome) và Desktop màn hình rộng.",
        "Giao diện Desktop PySide6 thiết kế chuẩn MVC (chủ đề Indigo cho Nhân viên, Teal cho Quản trị, hỗ trợ Sáng/Tối), tự động co giãn và cuộn thanh công cụ từ 900×600 px đến Full HD 1920×1080 px.",
    ),
    (
        "Kiểm tra hiển thị chuẩn trên Chrome DevTools với kích thước iPhone 12/13/14 (390px) và Desktop (1920px).",
        "Kiểm tra tự động bằng bộ UI Smoke Test (test_ui_smoke.py) ở kích thước tối thiểu 900×600 px không chồng lấn nút bấm.",
    ),
    (
        "Người dùng cuối (Web Mobile): Xem lịch làm việc cá nhân trên điện thoại, bấm chấm công Check-in / Check-out bằng định vị GPS Geofencing, xem lịch sử chấm công và nộp đơn giải trình khi quên bấm.",
        "Người dùng cuối (Ứng dụng AttendanceClient): Xem lịch làm việc cá nhân, bấm chấm công Check-in / Check-out bằng định vị GPS Geofencing (hoặc IP LAN được duyệt), phản hồi Random Check và gửi yêu cầu điều chỉnh công.",
    ),
    ("Điện thoại Nhân viên", "Máy trạm Nhân viên (AttendanceClient)"),
    # Đồng bộ Business Rules BR-05 & BR-06
    (
        "- BR-05 (Chống trùng lịch làm việc): Một nhân viên không thể được xếp vào 2 ca làm việc có khoảng thời gian đè lên nhau trong cùng một ngày.",
        "- BR-05 (Ràng buộc phân ca theo ngày & Ca qua đêm): Mỗi nhân viên tại một ngày làm việc (work_date) được gắn duy nhất một ca thông qua ràng buộc UniqueConstraint(employee_id, work_date), đồng thời hỗ trợ đầy đủ ca tối kéo dài qua 00:00 sang ngày hôm sau.",
    ),
    (
        "- BR-06 (Tính bất biến của dữ liệu đã chốt): Các bản ghi chấm công có cờ  is_locked = TRUE  không thể bị chỉnh sửa hoặc xóa bởi bất kỳ người dùng nào, kể cả tài khoản Quản trị. Mọi yêu cầu điều chỉnh phải lập biên bản đối soát bằng văn bản ngoài hệ thống.",
        "- BR-06 (Toàn vẹn lịch sử & Kiểm toán bất biến): Các danh mục phòng ban, chức vụ, ca làm, nhân sự và tài khoản khi xóa quản trị sẽ được chuyển sang trạng thái lưu trữ (active = FALSE) để không làm gãy lịch sử báo cáo; mọi thao tác duyệt sửa giờ công hay OT đều bắt buộc ghi vết JSON trước/sau vào bảng audit_logs.",
    ),
    # Kịch bản End-to-End Mục 5.3
    (
        "1. 06:45 (Trước ca 15 phút): Hoàng đến quán Hawa's Food, mở trình duyệt trên điện thoại cá nhân và truy cập trang Web Chấm công. Điện thoại tự động gửi Token JWT lưu trong LocalStorage để đăng nhập hệ thống (DF-01).",
        "1. 06:45 (Trước ca 15 phút): Hoàng đến quán Hawa's Food, mở ứng dụng AttendanceClient trên máy trạm đã được phê duyệt thiết bị (Machine Fingerprint SHA-256) và đăng nhập tài khoản nhân viên để nhận phiên Token JWT (DF-01).",
    ),
    (
        '2. 06:46: Hoàng nhấn nút lớn "BẤM VÀO CA". Trình duyệt kích hoạt cảm biến GPS trích xuất toạ độ: lat = 16.067805, lng = 108.220803 kèm bán kính sai số 8 m. Gói tin HTTPS POST được gửi lên Server trung tâm (DF-04).',
        '2. 06:46: Hoàng nhấn nút "CHECK-IN". Mô-đun LocationRequest (QtPositioning) trích xuất toạ độ GPS: lat = 16.067805, lng = 108.220803 kèm bán kính sai số 8 m và khóa chống trùng idempotency_key gửi qua HTTP/HTTPS POST lên FastAPI Server (DF-04).',
    ),
    (
        "Màn hình tự động cập nhật tên Hoàng từ trạng thái \"Chưa đến\" sang \"Đang làm việc\" màu xanh lá cây rực rỡ, kèm âm thanh thông báo nhẹ mà không cần bấm F5 tải lại trang.",
        "Giao diện Trung tâm điều hành (AttendanceAdmin) nhận sự kiện qua kênh WebSocket (/api/v1/ws) và tự động tăng bộ đếm nhân sự 'Đang có mặt' theo thời gian thực mà không cần bấm nút Làm mới.",
    ),
    (
        '5. 12:02 (Hết ca sáng): Hoàng nhấn nút "BẤM RA CA". Server thẩm định toạ độ d ≤ 50 m, tính tổng thời gian làm việc là 316 phút, cập nhật trường  check_out_time .',
        '5. 12:02 (Hết ca sáng): Hoàng nhấn nút "CHECK-OUT". Server thẩm định toạ độ d ≤ 50 m, tính tổng thời gian làm việc worked_minutes = 316 phút và cập nhật trường check_out_at.',
    ),
    (
        '6. Cuối tháng (Khóa sổ): Chủ quán Nguyễn Văn Nguyên thực hiện thao tác kiểm tra toàn bộ dữ liệu, xác nhận không còn đơn giải trình tồn đọng và nhấn "Khóa sổ kỳ công". Toàn bộ dữ liệu của Hoàng được gán cờ  is_locked = TRUE , sẵn sàng cho việc xuất file Excel đối soát tính công chính xác 100% (DF-06).',
        "6. Cuối tháng (Đối soát lương & Xuất báo cáo): Quản lý/Quản trị viên kiểm tra tab 'Duyệt điều chỉnh' và 'Duyệt làm thêm giờ', tổng hợp bảng lương chuyên cần tháng trên AttendanceAdmin và kết xuất tệp Excel (.xlsx) / PDF Unicode đối soát chính xác 100% (DF-06).",
    ),
    (
        "Hệ thống hiển thị lịch trên điện thoại của nhân viên",
        "Hệ thống hiển thị lịch trên ứng dụng AttendanceClient của nhân viên",
    ),
    (
        "công bố lịch xuống điện thoại nhân viên.",
        "đồng bộ lịch xuống ứng dụng AttendanceClient của nhân viên.",
    ),
    (
        "HTTPS PUT, yêu cầu Role =  OWNER .",
        "HTTPS PUT (/api/v1/settings), yêu cầu Role = ADMIN.",
    ),
    (
        "CHECK ( role  IN ('ADMIN', 'OWNER', 'MANAGER', 'EMPLOYEE'))",
        "Ánh xạ sang bảng roles chuẩn RBAC ('ADMIN', 'MANAGER', 'EMPLOYEE')",
    ),
    (
        "- Bảo vệ chống chỉnh sửa bằng cờ is_locked: Mọi câu lệnh  UPDATE  hoặc  DELETE  trên bảng  attendances  đều phải qua lớp kiểm tra điều kiện  WHERE is_locked = FALSE . Một khi chủ quán đã thực hiện khóa sổ kỳ công, cơ sở dữ liệu sẽ từ chối mọi tác động sửa đổi giờ làm.",
        "- Bảo vệ toàn vẹn dữ liệu đối soát: Ở mức thiết kế khái niệm (Hình 4.8 & Hình 6.1), trạng thái chốt sổ được biểu diễn qua cờ đóng băng is_locked; khi hiện thực hóa vật lý trên hệ quản trị PostgreSQL (attendance_lan) và SQLite 22 bảng (Mục 6.4), tính bất biến lịch sử được bảo đảm thông qua kiểm soát trạng thái đơn duyệt (PENDING/APPROVED/REJECTED), cơ chế lưu trữ mềm (active = FALSE) và nhật ký kiểm toán bất biến audit_logs.",
    ),
    # Đồng bộ số lượng API Chương 8 & Kết luận (16 + 27 + 20 = 63 mục API / 70 HTTP & WS methods)
    (
        "Toàn bộ 69 endpoint REST/WebSocket",
        "Toàn bộ 63 đầu mục API (70 phương thức HTTP REST & WebSocket)",
    ),
    (
        "toàn bộ 69 endpoint HTTP REST và WebSocket của hệ thống",
        "toàn bộ 63 đầu mục API (tương ứng 70 phương thức HTTP REST và WebSocket) của hệ thống",
    ),
    (
        "qua 69 API RESTful (FastAPI/Uvicorn, cổng TCP 8000)",
        "qua 63 đầu mục API RESTful/WebSocket (70 phương thức trên FastAPI/Uvicorn, cổng TCP 8000)",
    ),
    # Bỏ con số "120 trang" không đúng thực tế
    ("hoàn thiện báo cáo Word 120 trang.", "hoàn thiện báo cáo tổng kết đồ án."),
    ("và báo cáo Word 120 trang đã được đối soát", "và quyển báo cáo đồ án đã được đối soát"),
    # Đồng bộ PostgreSQL `attendance_lan` vừa triển khai
    (
        "Dữ liệu được lưu tập trung bằng SQLite trên máy Server",
        "Dữ liệu được quản trị tập trung trên hệ quản trị PostgreSQL (CSDL attendance_lan) hoặc SQLite WAL Mode tại máy Server",
    ),
    (
        "• 2. Mở rộng đa chi nhánh với PostgreSQL: Chuyển đổi linh hoạt sang cụm PostgreSQL (đã chuẩn bị sẵn kịch bản database_postgresql.sql) khi quán Hawa's Food mở rộng thành nhiều chi nhánh trên toàn quốc.",
        "• 2. Mở rộng cụm CSDL phân tán đa chi nhánh: Từ nền tảng CSDL PostgreSQL (attendance_lan) đang vận hành tại cơ sở Đà Nẵng, nâng cấp lên mô hình PostgreSQL Streaming Replication trên Cloud/VPS khi chuỗi Hawa's Food mở rộng nhiều chi nhánh.",
    ),
    # --- 7 chi tiết đối soát kỹ thuật sâu với mã nguồn thực tế ---
    # 1) RandomCheck result: VERIFIED / UNVERIFIED
    (
        "3. Nếu nhân viên phản hồi kịp thời: xác thực token và ghi nhận PASSED kèm response_ip.",
        "3. Nếu nhân viên phản hồi kịp thời: xác thực token và ghi nhận result = 'VERIFIED' kèm response_ip.",
    ),
    (
        "4. Nếu quá hạn expires_at chưa phản hồi: hệ thống chuyển result = 'EXPIRED'",
        "4. Nếu quá hạn expires_at chưa phản hồi: hệ thống chuyển result = 'UNVERIFIED'",
    ),
    ("kết quả PASSED/EXPIRED.", "kết quả PENDING / VERIFIED / UNVERIFIED."),
    # 2) MOD-03-02 ShiftAssignment upsert logic
    (
        "3. Đối với mỗi ngày làm việc work_date, kiểm tra ràng buộc duy nhất (employee_id, work_date) trong bảng shift_assignments và phát hiện chồng lấn khung giờ [new_start, new_end] với lịch đã tồn tại (new_start < existing_end ∧ new_end > existing_start).",
        "3. Đối với mỗi ngày làm việc work_date, áp dụng ràng buộc duy nhất uq_assignment_employee_date trên cặp (employee_id, work_date) trong bảng shift_assignments (mỗi nhân viên tối đa 1 ca/ngày, hỗ trợ ca qua đêm).",
    ),
    (
        "4. Nếu xảy ra xung đột: từ chối với mã lỗi HTTP 409 Conflict và thông báo rõ ngày/ca bị trùng.",
        "4. Nếu ngày đó nhân viên đã có ca, hệ thống thực hiện cập nhật đồng bộ (Upsert: existing.shift_id = payload.shift_id); nếu khoảng ngày không chứa thứ đã chọn thì trả HTTP 400.",
    ),
    (
        "5. Nếu hợp lệ: ghi hàng loạt bản ghi vào shift_assignments trong một giao dịch ACID và lưu AuditLog.",
        "5. Lưu hàng loạt bản ghi vào shift_assignments trong một giao dịch ACID và trả về danh sách assigned_dates.",
    ),
    (
        "CHECK ( status  IN ('ON_TIME', 'LATE', 'EARLY_LEAVE', 'MISSING_OUT', 'ABSENT'))",
        "Ánh xạ Enum AttendanceStatus: OPEN, ON_TIME, LATE, EARLY_LEAVE, LATE_AND_EARLY",
    ),
    (
        "Đọc bảng employees, shifts, shift_assignments; Ghi bảng shift_assignments, notifications, audit_logs.",
        "Đọc bảng employees, shifts, shift_assignments; Ghi / Cập nhật bảng shift_assignments.",
    ),
    # 3) BR-02, BR-03, BR-04 & khung giờ Check-in [-4h, +8h]
    (
        '- BR-02 (Thời gian vào ca cho phép): Nhân viên được phép bấm check-in vào ca sớm tối đa 30 phút trước giờ bắt đầu ca. Bấm trước 30 phút hệ thống sẽ thông báo: "Chưa tới khung giờ điểm danh của ca này".',
        '- BR-02 (Khung giờ nhận diện ca làm việc): Hệ thống cho phép nhận diện ca làm việc hiện hành trong cửa sổ từ [Giờ bắt đầu ca − 4 giờ] đến [Giờ kết thúc ca + 8 giờ] (hỗ trợ cả ca qua đêm). Bấm ngoài cửa sổ này Server trả HTTP 409: "Không có ca làm phù hợp tại thời điểm hiện tại".',
    ),
    (
        "- Check-in từ [Giờ bắt đầu ca - 30 phút] đến [Giờ bắt đầu ca + 5 phút]: Ghi nhận  ON_TIME  (Đúng giờ).",
        "- Check-in trước hoặc trong ngưỡng [Giờ bắt đầu ca + late_grace_minutes]: Ghi nhận không đi muộn (trạng thái OPEN khi đang trong ca và ON_TIME khi hoàn tất đủ giờ).",
    ),
    (
        "- Check-in sau [Giờ bắt đầu ca + 5 phút]: Ghi nhận  LATE  (Đi trễ), tự động tính số phút trễ.",
        "- Check-in sau [Giờ bắt đầu ca + late_grace_minutes]: Ghi nhận LATE (Đi trễ) và tự động tính chính xác số phút late_minutes.",
    ),
    (
        "- Check-out trước [Giờ kết thúc ca - 10 phút]: Ghi nhận  EARLY_LEAVE  (Về sớm), tự động tính số phút về sớm.",
        "- Check-out trước [Giờ kết thúc ca − early_grace_minutes]: Ghi nhận EARLY_LEAVE (hoặc LATE_AND_EARLY nếu vừa đi muộn vừa về sớm), tự động tính early_leave_minutes.",
    ),
    (
        "- Check-out từ [Giờ kết thúc ca - 10 phút] trở đi: Ghi nhận hoàn thành ca chuẩn.",
        "- Check-out từ [Giờ kết thúc ca − early_grace_minutes] trở đi: Ghi nhận hoàn thành ca; nếu vượt sau giờ kết thúc ca sẽ tự động tính overtime_minutes ở trạng thái PENDING.",
    ),
    (
        "quy định thời gian cho phép đến sớm (15 – 30 phút).",
        "cấu hình thời gian nghỉ giữa ca (break_minutes) và dung sai đi muộn / về sớm (late_grace_minutes, early_grace_minutes).",
    ),
    (
        "- Server lấy giờ hiện tại (06:46) so sánh với giờ bắt đầu ca sáng (07:00): Nằm trong khung cho phép sớm 30 phút → Ghi bản ghi vào bảng  attendances  với trạng thái  ON_TIME .",
        "- Server lấy giờ hiện tại (06:46) đối chiếu với ca sáng (07:00): Nằm trong cửa sổ nhận diện ca hợp lệ và không vượt dung sai muộn → Ghi bản ghi vào bảng attendance_records với late_minutes = 0.",
    ),
    (
        "nhưng chưa mở quyền bấm Check-in (cho đến trước giờ bắt đầu 30 phút).",
        "và mở quyền bấm Check-in khi bước vào cửa sổ nhận diện ca hợp lệ của Server.",
    ),
    # 4) MOD-05-02 Overtime Review input & Notification
    (
        "hoặc số phút OT đề nghị duyệt (approved_overtime_minutes) và ghi chú review_note.",
        "hoặc quyết định phê duyệt tăng ca ReviewIn (approve: True/False kèm ghi chú note).",
    ),
    (
        "3. Với duyệt tăng ca: Manager/Admin xác nhận số phút hợp lệ (0 <= approved_overtime_minutes <= overtime_minutes) và chuyển overtime_status sang APPROVED hoặc REJECTED.",
        "3. Với duyệt tăng ca: Manager/Admin phê duyệt (approve = True → gán approved_overtime_minutes = overtime_minutes) hoặc từ chối (approve = False → gán approved_overtime_minutes = 0), chuyển overtime_status sang APPROVED/REJECTED, ghi AuditLog và phát sự kiện WebSocket.",
    ),
    (
        "Bản ghi chấm công được chuẩn hóa dữ liệu công/tăng ca, gửi Notification cho nhân viên và lưu vết đầy đủ trong audit_logs.",
        "Bản ghi chấm công được chuẩn hóa dữ liệu công/tăng ca, phát thông báo đồng bộ qua WebSocket và lưu vết đầy đủ trong audit_logs.",
    ),
    # 5) Client WebSocket library & class name (websockets + RealtimeThread)
    (
        "máy chủ phát sự kiện  WS_ATTENDANCE_SUCCESS  tới phòng (Room) của Quản lý ca qua WebSocket (FastAPI / QtWebSockets).",
        'máy chủ phát sự kiện JSON {"type": "attendance_changed"} qua kênh WebSocket (FastAPI ConnectionManager / Python websockets RealtimeThread).',
    ),
    ("httpx / urllib, QtWebSockets, Socket UDP", "httpx, websockets (QThread), Socket UDP"),
    ("RealtimeClient (client/app/network/realtime.py)", "RealtimeThread (client/app/network/realtime.py)"),
    (
        "Qt for Python (PySide6, QtPositioning, QtCharts, QtWebSockets) Documentation",
        "Qt for Python (PySide6, QtPositioning, QtCharts) & Python websockets Documentation",
    ),
    # 6) WebSocket & Payroll JSON payload fields
    (
        "Gói tin JSON:  { event: 'ATTENDANCE_UPDATE', userId, shiftId, status, time } .",
        'Gói tin JSON sự kiện: {"type": "attendance_changed"} (không phát tán thông tin nhạy cảm trên kênh broadcast).',
    ),
    (
        "- Server phát sự kiện WebSocket:  WS_ATTENDANCE_SUCCESS  chứa mã nhân viên và trạng thái (DF-05).",
        '- Server phát sự kiện WebSocket: {"type": "attendance_changed"} tới các phiên kết nối (DF-05).',
    ),
    (
        '"items": [{"employee_code": "NV001", "payable_days": 26, "total_pay": 7250000.0}]',
        '"items": [{"employee_code": "NV001", "scheduled_days": 26, "work_days": 26, "total_salary": 7250000.0}]',
    ),
    # 7) JWT 480 phút, quyền leave-balances, ca bất thường suspicious & đường dẫn file
    ("thời hạn sống tối đa 24 giờ;", "thời hạn sống mặc định 480 phút (8 giờ);"),
    ("Authenticated (GET) / MGR+", "ADMIN / MANAGER (GET), ADMIN (PUT)"),
    (
        "Xem quỹ phép cá nhân/nhân viên; Admin/Manager cấp số ngày phép năm.",
        "Manager/Admin tra cứu quỹ phép nhân viên theo phạm vi; Admin cấp/cập nhật số ngày phép năm.",
    ),
    (
        "Hệ thống tự động lọc các ca có vấn đề: Quên check-out ( MISSING_OUT ), Vắng không phép ( ABSENT ), hoặc đi trễ trên 60 phút để quản lý xử lý trước kỳ chốt.",
        "Hệ thống tự động gắn cờ nghi vấn (suspicious = True) và sinh cảnh báo SecurityAlert đối với các ca bất thường (thời lượng làm dưới 10 phút hoặc check-out trễ hơn giờ kết thúc ca quá 4 giờ) để quản lý hậu kiểm.",
    ),
    (
        "- Trạng thái MISSING_CHECKOUT (Quên bấm ra ca): Nếu nhân viên đã Check-in nhưng sau khi ca kết thúc quá 2 giờ vẫn không có dữ liệu Check-out, hệ thống tự động đóng ca với trạng thái quên Check-out để nhắc nhở.",
        "- Cảnh báo ca bất thường (SUSPICIOUS_ATTENDANCE): Nếu ca làm có thời lượng dưới 10 phút hoặc check-out trễ hơn giờ kết thúc ca quá 4 giờ (hoặc vẫn ở trạng thái OPEN chưa check-out), hệ thống tự động bật cờ suspicious = True và tạo SecurityAlert để Quản lý kiểm tra.",
    ),
    (
        "client/app/device_identity.pyserver/app/routes/attendance.py",
        "client/app/device_identity.py\nserver/app/api/routes/attendance.py",
    ),
    ("server/app/routes/attendance.py", "server/app/api/routes/attendance.py"),
]


def has_special_xml(paragraph) -> bool:
    """Không gộp run đối với các đoạn chứa hình ảnh (w:drawing) hoặc trường tự động (TOC/PAGE)."""
    xml = paragraph._p.xml
    return ("w:drawing" in xml) or ("w:fldChar" in xml) or ("w:instrText" in xml)


def clean_inline_text(text: str, is_code_cell: bool = False) -> str:
    """Làm sạch chuỗi LaTeX, backtick và Markdown link trong văn bản."""
    for src, dst in LATEX_REPLACEMENTS:
        text = text.replace(src, dst)

    # Quét các lệnh LaTeX lẻ còn sót
    text = text.replace(r"\rightarrow", "→")
    text = text.replace(r"\le", "≤")
    text = text.replace(r"\ge", "≥")
    text = re.sub(r"\\text\{([^}]*)\}", r"\1", text)
    text = text.replace(r"\,", " ")
    text = text.replace(r"\%", "%")

    # Xóa dấu $ bao quanh biểu thức toán ngắn còn sót (nếu có)
    text = re.sub(r"\$([^\$]{1,80})\$", r"\1", text)

    # Thay thế nội dung đồng bộ kiến trúc Client–Server MVC
    for src, dst in TEXT_REPLACEMENTS:
        if src in text:
            text = text.replace(src, dst)

    if not is_code_cell:
        # Xóa backtick `...` của Markdown
        text = text.replace("`", "")
        # Bỏ dấu *...* Markdown quanh nhãn in nghiêng
        text = re.sub(r"\*([^*\n]{1,120})\*", r"\1", text)

    return text


def fix_cover_table(doc: Document) -> dict[str, int]:
    """Xóa dòng Tên nhóm trên trang bìa và sửa dấu đóng ngoặc MSSV cho thành viên 4 & 5."""
    stats = {"removed_group_row": 0, "fixed_member_brackets": 0}
    if not doc.tables:
        return stats

    cover_cell = doc.tables[0].rows[0].cells[0]
    paragraphs = list(cover_cell.paragraphs)

    # Tìm mẫu run đóng ngoặc ') ' từ dòng thành viên 1 để giữ nguyên font/size/color
    closing_run_template = None
    number_run_template = None
    for p in paragraphs:
        if "1. Ngô Đức An" in p.text and len(p.runs) >= 3:
            number_run_template = p.runs[1]._r
            closing_run_template = p.runs[2]._r
            break

    for p in paragraphs:
        txt = p.text.strip()
        if txt.startswith("Tên nhóm thực hiện"):
            p._element.getparent().remove(p._element)
            stats["removed_group_row"] += 1
        elif txt.startswith("4. Nguyễn Ngọc Thương") and not txt.endswith(")"):
            if number_run_template is not None and closing_run_template is not None:
                placeholder_r = copy.deepcopy(number_run_template)
                for t in placeholder_r.findall(qn("w:t")):
                    t.text = ".........."
                close_r = copy.deepcopy(closing_run_template)
                p._p.append(placeholder_r)
                p._p.append(close_r)
            else:
                p.add_run("..........)")
            stats["fixed_member_brackets"] += 1
        elif txt.startswith("5. Vũ Huy Hoàng") and not txt.endswith(")"):
            if closing_run_template is not None:
                close_r = copy.deepcopy(closing_run_template)
                p._p.append(close_r)
            else:
                p.add_run(")")
            stats["fixed_member_brackets"] += 1

    return stats


def update_git_progress_table(doc: Document) -> bool:
    """Cập nhật Bảng 7.4 (Lịch sử commit Git thực tế của cả 5 thành viên)."""
    for tbl in doc.tables:
        if len(tbl.rows) >= 6 and "Mốc thời gian / Commit" in tbl.rows[0].cells[0].text:
            # Cập nhật dòng Vũ Huy Hoàng & Nguyễn Ngọc Thương có đủ mã commit GitHub mới nhất
            for row in tbl.rows[1:]:
                who = row.cells[1].text.strip()
                if who == "Vũ Huy Hoàng":
                    row.cells[0].paragraphs[0].runs[0].text = "30/11/2026 (a4b465f)"
                    for r in row.cells[0].paragraphs[0].runs[1:]:
                        r.text = ""
                elif who == "Nguyễn Ngọc Thương":
                    row.cells[0].paragraphs[0].runs[0].text = "01/12/2026 (0597b17)"
                    for r in row.cells[0].paragraphs[0].runs[1:]:
                        r.text = ""
            return True
    return False


def process_paragraph(p, is_code_cell: bool = False) -> int:
    """Làm sạch từng đoạn văn mà vẫn bảo toàn định dạng in đậm/nghiêng/màu sắc của từng Run."""
    if has_special_xml(p) or not p.runs:
        return 0

    full_before = p.text
    if not full_before.strip():
        return 0

    # Đặc biệt: Link chết d:/MMT ở Phụ lục A
    if "file:///d:/MMT/" in full_before or "HAWAS_FOOD_HOAN_CHINH_13_TRANG.drawio" in full_before:
        p.runs[0].text = (
            "Tệp sơ đồ gốc đính kèm trong hồ sơ đồ án: "
            "HAWAS_FOOD_HOAN_CHINH_13_SO_DO.drawio (gồm đầy đủ 13 trang sơ đồ kỹ thuật chuẩn Draw.io)."
        )
        for r in p.runs[1:]:
            r.text = ""
        return 1

    changes = 0
    # Bước 1: Sửa trực tiếp trên từng run để giữ nguyên 100% định dạng rPr của từng run
    for r in p.runs:
        if r.text:
            cleaned = clean_inline_text(r.text, is_code_cell=is_code_cell)
            if cleaned != r.text:
                # Nếu run gốc có dạng *...* thì bật in nghiêng thật của Word
                if re.fullmatch(r"\s*\*[^*\n]+\*\s*", r.text) and not is_code_cell:
                    r.italic = True
                r.text = cleaned
                changes += 1

    # Bước 2: Nếu có chuỗi mục tiêu bị cắt ngang qua nhiều run, xử lý trên toàn câu
    full_after_runs = p.text
    full_cleaned = clean_inline_text(full_after_runs, is_code_cell=is_code_cell)
    if full_cleaned != full_after_runs:
        # Giữ nguyên run đầu tiên nếu nó là tiêu đề in đậm (ví dụ '- Phía Client (...):')
        if len(p.runs) >= 2 and p.runs[0].bold and ":" in p.runs[0].text:
            prefix = p.runs[0].text
            if full_cleaned.startswith(prefix):
                p.runs[1].text = full_cleaned[len(prefix) :]
                for r in p.runs[2:]:
                    r.text = ""
                changes += 1
                return changes
        p.runs[0].text = full_cleaned
        for r in p.runs[1:]:
            r.text = ""
        changes += 1

    return changes


def is_code_snippet_table(tbl) -> bool:
    if len(tbl.rows) == 1 and len(tbl.rows[0].cells) == 1:
        sample = tbl.rows[0].cells[0].text
        return any(
            kw in sample
            for kw in (
                "def ",
                "@event.listens_for",
                "POST /api/v1/",
                "HTTP/1.1",
                "EARTH_RADIUS_METERS",
                "Request Payload",
                "setup.ps1",
                "DATABASE_URL=",
                "├──",
            )
        )
    return False


def main() -> None:
    doc = Document(str(DOCX_PATH))

    # Xóa tên nhóm trong metadata nếu có
    for attr in ("author", "comments", "subject", "title", "keywords"):
        val = getattr(doc.core_properties, attr, None)
        if isinstance(val, str) and "huan" in val.lower():
            setattr(doc.core_properties, attr, "")

    cover_stats = fix_cover_table(doc)
    git_updated = update_git_progress_table(doc)

    para_changes = 0
    for p in doc.paragraphs:
        para_changes += process_paragraph(p, is_code_cell=False)

    table_changes = 0
    for t_idx, tbl in enumerate(doc.tables):
        if t_idx == 0:
            continue
        code_tbl = is_code_snippet_table(tbl)
        seen_cells = set()
        for row in tbl.rows:
            for cell in row.cells:
                if cell._tc in seen_cells:
                    continue
                seen_cells.add(cell._tc)
                for p in cell.paragraphs:
                    table_changes += process_paragraph(p, is_code_cell=code_tbl)

    for section in doc.sections:
        for hf in (section.header, section.footer):
            if hf:
                for p in hf.paragraphs:
                    process_paragraph(p, is_code_cell=False)

    doc.save(str(DOCX_PATH))
    print(
        f"DONE: cover={cover_stats}, git_table_updated={git_updated}, "
        f"body_paragraphs_updated={para_changes}, table_cells_updated={table_changes}"
    )


if __name__ == "__main__":
    main()
