-- =============================================================================
-- HỆ THỐNG QUẢN LÝ & CHẤM CÔNG TRỰC TUYẾN ĐỊNH VỊ GEOFENCING THỜI GIAN THỰC
-- QUÁN HAWA'S FOOD ĐÀ NẴNG — KỊCH BẢN CƠ SỞ DỮ LIỆU POSTGRESQL (CHUẨN MVC)
-- =============================================================================
-- Tên Database (DB Name): attendance_lan
--
-- Hướng dẫn khởi tạo trong PostgreSQL (pgAdmin 4 / DBeaver / psql):
--   Bước 1: Tạo Database tên là: attendance_lan (UTF-8)
--           CREATE DATABASE attendance_lan WITH ENCODING 'UTF8';
--   Bước 2: Kết nối vào database `attendance_lan` và chạy (Execute) toàn bộ file này.
--   Bước 3: Cấu hình trong file `server/.env`:
--           DATABASE_URL=postgresql+psycopg2://postgres:MAT_KHAU_CUA_BAN@localhost:5432/attendance_lan
--
-- Tài khoản mẫu sau khi import (mật khẩu chung: 123456):
--   - admin  (ADMIN)    : Ngô Đức An (NV001)
--   - manage (MANAGER)  : Nguyễn Văn Nguyên (NV002)
--   - user1  (EMPLOYEE) : Trần Đức Trí (NV003)
--   - user2  (EMPLOYEE) : Vũ Huy Hoàng (NV004)
--   - user3  (EMPLOYEE) : Nguyễn Ngọc Thương (NV005)
-- =============================================================================

BEGIN;

-- Xóa các bảng cũ theo thứ tự phụ thuộc khóa ngoại nếu import lại
DROP TABLE IF EXISTS idempotency_records CASCADE;
DROP TABLE IF EXISTS system_settings CASCADE;
DROP TABLE IF EXISTS audit_logs CASCADE;
DROP TABLE IF EXISTS notifications CASCADE;
DROP TABLE IF EXISTS security_alerts CASCADE;
DROP TABLE IF EXISTS random_checks CASCADE;
DROP TABLE IF EXISTS login_sessions CASCADE;
DROP TABLE IF EXISTS leave_requests CASCADE;
DROP TABLE IF EXISTS leave_balances CASCADE;
DROP TABLE IF EXISTS leave_types CASCADE;
DROP TABLE IF EXISTS attendance_adjustments CASCADE;
DROP TABLE IF EXISTS attendance_records CASCADE;
DROP TABLE IF EXISTS devices CASCADE;
DROP TABLE IF EXISTS shift_assignments CASCADE;
DROP TABLE IF EXISTS shifts CASCADE;
DROP TABLE IF EXISTS users CASCADE;
DROP TABLE IF EXISTS employees CASCADE;
DROP TABLE IF EXISTS positions CASCADE;
DROP TABLE IF EXISTS departments CASCADE;
DROP TABLE IF EXISTS role_permissions CASCADE;
DROP TABLE IF EXISTS permissions CASCADE;
DROP TABLE IF EXISTS roles CASCADE;

-- =============================================================================
-- 1. TẠO CẤU TRÚC 22 BẢNG (KHỚP 100% VỚI TẦNG MODEL `server/app/models/entities.py`)
-- =============================================================================

CREATE TABLE roles (
    id SERIAL PRIMARY KEY,
    name VARCHAR(30) NOT NULL UNIQUE,
    description VARCHAR(255)
);
CREATE INDEX ix_roles_name ON roles (name);

CREATE TABLE permissions (
    id SERIAL PRIMARY KEY,
    code VARCHAR(80) NOT NULL UNIQUE,
    description VARCHAR(255)
);

CREATE TABLE role_permissions (
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE departments (
    id SERIAL PRIMARY KEY,
    code VARCHAR(30) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL UNIQUE,
    manager_employee_id INTEGER,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_departments_code ON departments (code);

CREATE TABLE positions (
    id SERIAL PRIMARY KEY,
    code VARCHAR(30) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL UNIQUE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE employees (
    id SERIAL PRIMARY KEY,
    employee_code VARCHAR(30) NOT NULL UNIQUE,
    full_name VARCHAR(160) NOT NULL,
    email VARCHAR(190) NOT NULL UNIQUE,
    phone VARCHAR(30),
    department_id INTEGER REFERENCES departments(id),
    position_id INTEGER REFERENCES positions(id),
    hire_date DATE,
    base_salary NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    attendance_bonus NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    overtime_multiplier NUMERIC(4, 2) NOT NULL DEFAULT 1.50,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_employees_employee_code ON employees (employee_code);
CREATE INDEX ix_employees_full_name ON employees (full_name);
CREATE INDEX ix_employees_email ON employees (email);
CREATE INDEX ix_employees_department_id ON employees (department_id);
CREATE INDEX ix_employees_active ON employees (active);

ALTER TABLE departments
    ADD CONSTRAINT fk_department_manager
    FOREIGN KEY (manager_employee_id) REFERENCES employees(id);

CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role_id INTEGER NOT NULL REFERENCES roles(id),
    employee_id INTEGER UNIQUE REFERENCES employees(id),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    failed_login_count INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ,
    password_changed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_users_username ON users (username);
CREATE INDEX ix_users_role_id ON users (role_id);

CREATE TABLE shifts (
    id SERIAL PRIMARY KEY,
    code VARCHAR(30) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    break_minutes INTEGER NOT NULL DEFAULT 0,
    late_grace_minutes INTEGER NOT NULL DEFAULT 0,
    early_grace_minutes INTEGER NOT NULL DEFAULT 0,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE shift_assignments (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    shift_id INTEGER NOT NULL REFERENCES shifts(id),
    work_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_assignment_employee_date UNIQUE (employee_id, work_date)
);
CREATE INDEX ix_shift_assignments_employee_id ON shift_assignments (employee_id);
CREATE INDEX ix_shift_assignments_work_date ON shift_assignments (work_date);

CREATE TABLE devices (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    fingerprint_hash VARCHAR(128) NOT NULL,
    device_name VARCHAR(160) NOT NULL,
    approved BOOLEAN NOT NULL DEFAULT FALSE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    last_ip VARCHAR(64),
    last_seen_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_device_employee_fingerprint UNIQUE (employee_id, fingerprint_hash)
);
CREATE INDEX ix_devices_employee_id ON devices (employee_id);

CREATE TABLE attendance_records (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    shift_id INTEGER NOT NULL REFERENCES shifts(id),
    work_date DATE NOT NULL,
    check_in_at TIMESTAMPTZ NOT NULL,
    check_out_at TIMESTAMPTZ,
    check_in_ip VARCHAR(64) NOT NULL,
    check_out_ip VARCHAR(64),
    check_in_latitude DOUBLE PRECISION,
    check_in_longitude DOUBLE PRECISION,
    check_in_accuracy_meters DOUBLE PRECISION,
    check_out_latitude DOUBLE PRECISION,
    check_out_longitude DOUBLE PRECISION,
    check_out_accuracy_meters DOUBLE PRECISION,
    check_in_geofence_distance_meters DOUBLE PRECISION,
    check_out_geofence_distance_meters DOUBLE PRECISION,
    device_id INTEGER REFERENCES devices(id),
    status VARCHAR(30) NOT NULL DEFAULT 'OPEN',
    late_minutes INTEGER NOT NULL DEFAULT 0,
    early_leave_minutes INTEGER NOT NULL DEFAULT 0,
    worked_minutes INTEGER NOT NULL DEFAULT 0,
    break_minutes INTEGER NOT NULL DEFAULT 0,
    overtime_minutes INTEGER NOT NULL DEFAULT 0,
    approved_overtime_minutes INTEGER NOT NULL DEFAULT 0,
    overtime_status VARCHAR(30) NOT NULL DEFAULT 'NONE',
    overtime_reviewed_by INTEGER REFERENCES users(id),
    overtime_review_note TEXT,
    overtime_reviewed_at TIMESTAMPTZ,
    suspicious BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_attendance_employee_day_shift UNIQUE (employee_id, work_date, shift_id)
);
CREATE INDEX ix_attendance_records_employee_id ON attendance_records (employee_id);
CREATE INDEX ix_attendance_records_work_date ON attendance_records (work_date);
CREATE INDEX ix_attendance_records_overtime_status ON attendance_records (overtime_status);
CREATE INDEX ix_attendance_date_status ON attendance_records (work_date, status);

CREATE TABLE attendance_adjustments (
    id SERIAL PRIMARY KEY,
    attendance_id INTEGER NOT NULL REFERENCES attendance_records(id),
    requested_by INTEGER NOT NULL REFERENCES users(id),
    proposed_check_in TIMESTAMPTZ,
    proposed_check_out TIMESTAMPTZ,
    reason TEXT NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    reviewed_by INTEGER REFERENCES users(id),
    review_note TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_attendance_adjustments_attendance_id ON attendance_adjustments (attendance_id);

CREATE TABLE leave_types (
    id SERIAL PRIMARY KEY,
    code VARCHAR(30) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    paid BOOLEAN NOT NULL DEFAULT TRUE,
    deduct_balance BOOLEAN NOT NULL DEFAULT TRUE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE leave_balances (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    leave_type_id INTEGER NOT NULL REFERENCES leave_types(id),
    year INTEGER NOT NULL,
    allocated_days NUMERIC(6, 2) NOT NULL DEFAULT 0.00,
    used_days NUMERIC(6, 2) NOT NULL DEFAULT 0.00,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_leave_balance UNIQUE (employee_id, leave_type_id, year)
);
CREATE INDEX ix_leave_balances_employee_id ON leave_balances (employee_id);

CREATE TABLE leave_requests (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    leave_type_id INTEGER NOT NULL REFERENCES leave_types(id),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    days NUMERIC(6, 2) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    reviewed_by INTEGER REFERENCES users(id),
    review_note TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_leave_requests_employee_id ON leave_requests (employee_id);
CREATE INDEX ix_leave_requests_status ON leave_requests (status);

CREATE TABLE login_sessions (
    id VARCHAR(64) PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    client_ip VARCHAR(64) NOT NULL,
    device_fingerprint VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    last_seen_at TIMESTAMPTZ
);
CREATE INDEX ix_login_sessions_user_id ON login_sessions (user_id);
CREATE INDEX ix_login_sessions_created_at ON login_sessions (created_at);
CREATE INDEX ix_login_sessions_expires_at ON login_sessions (expires_at);

CREATE TABLE random_checks (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    attendance_id INTEGER REFERENCES attendance_records(id),
    challenge_token_hash VARCHAR(64) NOT NULL UNIQUE,
    sent_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    responded_at TIMESTAMPTZ,
    result VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    response_ip VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_random_checks_employee_id ON random_checks (employee_id);
CREATE INDEX ix_random_checks_expires_at ON random_checks (expires_at);

CREATE TABLE security_alerts (
    id SERIAL PRIMARY KEY,
    employee_id INTEGER REFERENCES employees(id),
    alert_type VARCHAR(80) NOT NULL,
    severity VARCHAR(20) NOT NULL DEFAULT 'MEDIUM',
    description TEXT NOT NULL,
    evidence JSONB,
    status VARCHAR(30) NOT NULL DEFAULT 'OPEN',
    resolved_by INTEGER REFERENCES users(id),
    resolution_note TEXT,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_security_alerts_employee_id ON security_alerts (employee_id);
CREATE INDEX ix_security_alerts_alert_type ON security_alerts (alert_type);
CREATE INDEX ix_security_alerts_status ON security_alerts (status);

CREATE TABLE notifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title VARCHAR(160) NOT NULL,
    message TEXT NOT NULL,
    category VARCHAR(50) NOT NULL DEFAULT 'SYSTEM',
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);

CREATE TABLE audit_logs (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(80),
    entity_id VARCHAR(80),
    client_ip VARCHAR(64),
    before_data JSONB,
    after_data JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_audit_logs_user_id ON audit_logs (user_id);
CREATE INDEX ix_audit_logs_action ON audit_logs (action);
CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);

CREATE TABLE system_settings (
    key VARCHAR(100) PRIMARY KEY,
    value JSONB NOT NULL,
    description VARCHAR(255),
    updated_by INTEGER REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE idempotency_records (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    operation VARCHAR(50) NOT NULL,
    request_key VARCHAR(100) NOT NULL,
    response_data JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_idempotency_request UNIQUE (user_id, operation, request_key)
);
CREATE INDEX ix_idempotency_records_user_id ON idempotency_records (user_id);
CREATE INDEX ix_idempotency_records_created_at ON idempotency_records (created_at);

-- =============================================================================
-- 2. NẠP DỮ LIỆU MẪU CHUẨN QUÁN HAWA'S FOOD ĐÀ NẴNG (5 THÀNH VIÊN NHÓM)
-- =============================================================================

-- 2.1. Vai trò (RBAC)
INSERT INTO roles (id, name, description) VALUES
    (1, 'ADMIN', 'Quản trị toàn hệ thống'),
    (2, 'MANAGER', 'Quản lý ca / Chủ quán Hawa''s Food'),
    (3, 'EMPLOYEE', 'Nhân viên chấm công');

-- 2.2. Phòng ban
INSERT INTO departments (id, code, name, manager_employee_id, active) VALUES
    (1, 'VH', 'Vận hành Quán Hawa''s Food', NULL, TRUE),
    (2, 'PV', 'Phục vụ & Thu ngân', NULL, TRUE);

-- 2.3. Chức vụ
INSERT INTO positions (id, code, name, active) VALUES
    (1, 'ADM', 'Quản trị hệ thống', TRUE),
    (2, 'MGR', 'Quản lý ca', TRUE),
    (3, 'SRV', 'Nhân viên phục vụ', TRUE),
    (4, 'BAR', 'Nhân viên pha chế', TRUE),
    (5, 'CSH', 'Thu ngân', TRUE);

-- 2.4. Hồ sơ 5 nhân sự (5 thành viên nhóm)
INSERT INTO employees (
    id, employee_code, full_name, email, phone,
    department_id, position_id, hire_date,
    base_salary, attendance_bonus, overtime_multiplier, active
) VALUES
    (1, 'NV001', 'Ngô Đức An',         'an.ngo@hawasfood.vn',     '0905114534', 1, 1, CURRENT_DATE - INTERVAL '6 months', 18000000.00, 1500000.00, 1.50, TRUE),
    (2, 'NV002', 'Nguyễn Văn Nguyên',  'nguyen.nv@hawasfood.vn',  '0905115201', 1, 2, CURRENT_DATE - INTERVAL '6 months', 14000000.00, 1200000.00, 1.50, TRUE),
    (3, 'NV003', 'Trần Đức Trí',       'tri.td@hawasfood.vn',     '0905114889', 1, 3, CURRENT_DATE - INTERVAL '6 months',  8500000.00,  800000.00, 1.50, TRUE),
    (4, 'NV004', 'Vũ Huy Hoàng',       'hoang.vh@hawasfood.vn',   '0905114776', 1, 4, CURRENT_DATE - INTERVAL '6 months',  9000000.00,  800000.00, 1.50, TRUE),
    (5, 'NV005', 'Nguyễn Ngọc Thương', 'thuong.nn@hawasfood.vn',  '0905115042', 2, 5, CURRENT_DATE - INTERVAL '6 months',  8500000.00,  800000.00, 1.50, TRUE);

UPDATE departments SET manager_employee_id = 2 WHERE id = 1;

-- 2.5. Tài khoản đăng nhập (Mật khẩu chung: 123456 — Argon2id hash chuẩn của Python pwdlib)
INSERT INTO users (id, username, password_hash, role_id, employee_id, active, failed_login_count) VALUES
    (1, 'admin',  '$argon2id$v=19$m=65536,t=3,p=4$deLFVSqxlSwqY+4gTPsbxw$Oo+C4xk7s+H5IhZ9rARyE/d+Y7eHww3Bh3L6ya8/fcE', 1, 1, TRUE, 0),
    (2, 'manage', '$argon2id$v=19$m=65536,t=3,p=4$deLFVSqxlSwqY+4gTPsbxw$Oo+C4xk7s+H5IhZ9rARyE/d+Y7eHww3Bh3L6ya8/fcE', 2, 2, TRUE, 0),
    (3, 'user1',  '$argon2id$v=19$m=65536,t=3,p=4$deLFVSqxlSwqY+4gTPsbxw$Oo+C4xk7s+H5IhZ9rARyE/d+Y7eHww3Bh3L6ya8/fcE', 3, 3, TRUE, 0),
    (4, 'user2',  '$argon2id$v=19$m=65536,t=3,p=4$deLFVSqxlSwqY+4gTPsbxw$Oo+C4xk7s+H5IhZ9rARyE/d+Y7eHww3Bh3L6ya8/fcE', 3, 4, TRUE, 0),
    (5, 'user3',  '$argon2id$v=19$m=65536,t=3,p=4$deLFVSqxlSwqY+4gTPsbxw$Oo+C4xk7s+H5IhZ9rARyE/d+Y7eHww3Bh3L6ya8/fcE', 3, 5, TRUE, 0);

-- 2.6. Danh mục 4 ca làm việc chuẩn
INSERT INTO shifts (id, code, name, start_time, end_time, break_minutes, late_grace_minutes, early_grace_minutes, active) VALUES
    (1, 'CA1',  'Ca Sáng (07:00 - 12:00)',             '07:00:00', '12:00:00',  0, 10,  5, TRUE),
    (2, 'CA2',  'Ca Chiều (12:00 - 17:00)',            '12:00:00', '17:00:00',  0, 10,  5, TRUE),
    (3, 'CA3',  'Ca Tối (17:00 - 22:00)',              '17:00:00', '22:00:00',  0, 10,  5, TRUE),
    (4, 'FULL', 'Ca Hành Chính / Demo (06:00 - 22:00)', '06:00:00', '22:00:00', 60, 15, 10, TRUE);

-- 2.7. Lịch phân ca (Hôm nay, 2 ngày trước và ngày mai)
INSERT INTO shift_assignments (employee_id, shift_id, work_date) VALUES
    (1, 4, CURRENT_DATE), (2, 4, CURRENT_DATE), (3, 4, CURRENT_DATE), (4, 4, CURRENT_DATE), (5, 4, CURRENT_DATE),
    (1, 1, CURRENT_DATE - 1), (2, 1, CURRENT_DATE - 1), (3, 1, CURRENT_DATE - 1), (4, 2, CURRENT_DATE - 1), (5, 3, CURRENT_DATE - 1),
    (1, 1, CURRENT_DATE - 2), (2, 1, CURRENT_DATE - 2), (3, 1, CURRENT_DATE - 2), (4, 2, CURRENT_DATE - 2), (5, 3, CURRENT_DATE - 2),
    (1, 1, CURRENT_DATE + 1), (2, 1, CURRENT_DATE + 1), (3, 1, CURRENT_DATE + 1), (4, 2, CURRENT_DATE + 1), (5, 3, CURRENT_DATE + 1);

-- 2.8. Bản ghi chấm công mẫu
INSERT INTO attendance_records (
    employee_id, shift_id, work_date, check_in_at, check_out_at,
    check_in_ip, check_out_ip,
    check_in_latitude, check_in_longitude, check_in_geofence_distance_meters,
    check_out_latitude, check_out_longitude, check_out_geofence_distance_meters,
    status, late_minutes, early_leave_minutes, worked_minutes, break_minutes,
    overtime_minutes, approved_overtime_minutes, overtime_status, suspicious
) VALUES
    (1, 1, CURRENT_DATE - 1, (CURRENT_DATE - 1) + TIME '00:02:00' AT TIME ZONE 'UTC', (CURRENT_DATE - 1) + TIME '05:30:00' AT TIME ZONE 'UTC', '127.0.0.1', '127.0.0.1', 16.067800, 108.220800, 10.5, 16.067810, 108.220810, 12.0, 'ON_TIME', 0, 0, 328, 0, 30, 0, 'PENDING', FALSE),
    (2, 1, CURRENT_DATE - 1, (CURRENT_DATE - 1) + TIME '00:01:00' AT TIME ZONE 'UTC', (CURRENT_DATE - 1) + TIME '05:00:00' AT TIME ZONE 'UTC', '127.0.0.1', '127.0.0.1', 16.067800, 108.220800, 11.2, 16.067810, 108.220810, 13.0, 'ON_TIME', 0, 0, 299, 0,  0, 0, 'NONE',    FALSE),
    (3, 1, CURRENT_DATE - 1, (CURRENT_DATE - 1) + TIME '00:15:00' AT TIME ZONE 'UTC', (CURRENT_DATE - 1) + TIME '05:00:00' AT TIME ZONE 'UTC', '127.0.0.1', '127.0.0.1', 16.067800, 108.220800, 14.0, 16.067810, 108.220810, 15.0, 'LATE',    5, 0, 285, 0,  0, 0, 'NONE',    FALSE),
    (4, 2, CURRENT_DATE - 1, (CURRENT_DATE - 1) + TIME '05:00:00' AT TIME ZONE 'UTC', (CURRENT_DATE - 1) + TIME '10:00:00' AT TIME ZONE 'UTC', '127.0.0.1', '127.0.0.1', 16.067800, 108.220800,  8.5, 16.067810, 108.220810,  9.0, 'ON_TIME', 0, 0, 300, 0,  0, 0, 'NONE',    FALSE),
    (5, 3, CURRENT_DATE - 1, (CURRENT_DATE - 1) + TIME '10:00:00' AT TIME ZONE 'UTC', (CURRENT_DATE - 1) + TIME '15:00:00' AT TIME ZONE 'UTC', '127.0.0.1', '127.0.0.1', 16.067800, 108.220800, 18.0, 16.067810, 108.220810, 19.0, 'ON_TIME', 0, 0, 300, 0,  0, 0, 'NONE',    FALSE);

-- 2.9. Danh mục Loại nghỉ phép & Quỹ phép
INSERT INTO leave_types (id, code, name, paid, deduct_balance, active) VALUES
    (1, 'AL', 'Nghỉ phép năm',    TRUE,  TRUE,  TRUE),
    (2, 'SL', 'Nghỉ ốm',          TRUE,  TRUE,  TRUE),
    (3, 'UL', 'Nghỉ không lương', FALSE, FALSE, TRUE);

INSERT INTO leave_balances (employee_id, leave_type_id, year, allocated_days, used_days) VALUES
    (1, 1, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 12.00, 0.00), (1, 2, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 5.00, 0.00),
    (2, 1, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 12.00, 0.00), (2, 2, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 5.00, 0.00),
    (3, 1, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 12.00, 0.00), (3, 2, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 5.00, 0.00),
    (4, 1, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 12.00, 0.00), (4, 2, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 5.00, 0.00),
    (5, 1, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 12.00, 0.00), (5, 2, EXTRACT(YEAR FROM CURRENT_DATE)::INT, 5.00, 0.00);

INSERT INTO leave_requests (employee_id, leave_type_id, start_date, end_date, days, reason, status) VALUES
    (3, 1, CURRENT_DATE + 3, CURRENT_DATE + 4, 2.00, 'Xin nghỉ phép giải quyết việc gia đình', 'PENDING');

-- 2.10. Cấu hình hệ thống & Thông báo
INSERT INTO system_settings (key, value, description, updated_by) VALUES
    ('shop_geofence', '{"shop_name": "Quán Hawa''s Food Đà Nẵng", "latitude": 16.0678, "longitude": 108.2208, "radius_meters": 50}'::JSONB, 'Tọa độ Geofencing Haversine chuẩn của Quán Hawa''s Food Đà Nẵng', 1);

INSERT INTO notifications (user_id, title, message, category) VALUES
    (1, 'Chào mừng đến hệ thống Chấm công Hawa''s Food (PostgreSQL)', 'Hệ thống Python FastAPI + PostgreSQL theo mô hình MVC đã sẵn sàng hoạt động.', 'SYSTEM'),
    (2, 'Đơn nghỉ phép chờ duyệt', 'Bạn có 1 đơn nghỉ phép của nhân viên đang chờ phê duyệt.', 'LEAVE'),
    (3, 'Phân ca làm việc hôm nay', 'Lịch ca hôm nay đã được phân công, vui lòng check-in đúng giờ.', 'SYSTEM');

-- Đồng bộ lại bộ đếm tự tăng (SEQUENCE) của PostgreSQL sau khi chèn ID tường minh
SELECT setval(pg_get_serial_sequence('roles', 'id'), COALESCE((SELECT MAX(id) FROM roles), 1));
SELECT setval(pg_get_serial_sequence('departments', 'id'), COALESCE((SELECT MAX(id) FROM departments), 1));
SELECT setval(pg_get_serial_sequence('positions', 'id'), COALESCE((SELECT MAX(id) FROM positions), 1));
SELECT setval(pg_get_serial_sequence('employees', 'id'), COALESCE((SELECT MAX(id) FROM employees), 1));
SELECT setval(pg_get_serial_sequence('users', 'id'), COALESCE((SELECT MAX(id) FROM users), 1));
SELECT setval(pg_get_serial_sequence('shifts', 'id'), COALESCE((SELECT MAX(id) FROM shifts), 1));
SELECT setval(pg_get_serial_sequence('shift_assignments', 'id'), COALESCE((SELECT MAX(id) FROM shift_assignments), 1));
SELECT setval(pg_get_serial_sequence('attendance_records', 'id'), COALESCE((SELECT MAX(id) FROM attendance_records), 1));
SELECT setval(pg_get_serial_sequence('leave_types', 'id'), COALESCE((SELECT MAX(id) FROM leave_types), 1));
SELECT setval(pg_get_serial_sequence('leave_balances', 'id'), COALESCE((SELECT MAX(id) FROM leave_balances), 1));
SELECT setval(pg_get_serial_sequence('leave_requests', 'id'), COALESCE((SELECT MAX(id) FROM leave_requests), 1));
SELECT setval(pg_get_serial_sequence('notifications', 'id'), COALESCE((SELECT MAX(id) FROM notifications), 1));

COMMIT;
