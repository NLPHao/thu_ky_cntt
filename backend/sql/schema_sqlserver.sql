-- ==============================================================================
-- CƠ SỞ DỮ LIỆU SQL SERVER (T-SQL): THƯ KÝ ẢO KHOA CNTT - ĐH NHA TRANG
-- Dùng trực tiếp trong SQL Server Management Studio (SSMS) hoặc sqlcmd.
-- Sau khi chạy, mở mục "Database Diagrams" trong SSMS để vẽ sơ đồ ERD 8 bảng.
-- ==============================================================================

IF DB_ID(N'ThuKyAoKhoaCNTT') IS NULL
BEGIN
    CREATE DATABASE ThuKyAoKhoaCNTT;
END
GO

USE ThuKyAoKhoaCNTT;
GO

-- 1. Bảng người dùng (Quản trị Khoa / Giảng viên / Sinh viên Khoa CNTT)
IF OBJECT_ID(N'dbo.users', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.users (
        id            INT IDENTITY(1,1) PRIMARY KEY,
        username      NVARCHAR(80)  NOT NULL UNIQUE,
        full_name     NVARCHAR(150) NOT NULL,
        email         NVARCHAR(150) NOT NULL UNIQUE,
        password_hash NVARCHAR(255) NOT NULL DEFAULT N'',
        role          NVARCHAR(30)  NOT NULL DEFAULT N'student', -- student | lecturer | admin
        student_id    NVARCHAR(40)  NOT NULL DEFAULT N'',
        department    NVARCHAR(150) NOT NULL DEFAULT N'Khoa Công nghệ Thông tin',
        created_at    NVARCHAR(32)  NOT NULL
    );
END
GO

-- 2. Bảng khung giờ tiếp sinh viên cố định (Office Hours)
IF OBJECT_ID(N'dbo.office_hours', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.office_hours (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        lecturer_id     INT NULL,
        lecturer_name   NVARCHAR(150) NOT NULL,
        lecturer_email  NVARCHAR(150) NOT NULL,
        day_of_week     INT           NOT NULL, -- 0=Thứ 2 .. 6=Chủ nhật
        start_time      NVARCHAR(10)  NOT NULL, -- HH:MM
        end_time        NVARCHAR(10)  NOT NULL, -- HH:MM
        room            NVARCHAR(150) NOT NULL,
        CONSTRAINT FK_office_hours_users FOREIGN KEY (lecturer_id) REFERENCES dbo.users(id)
    );
END
GO

-- 3. Bảng lịch hẹn gặp giảng viên (tự duyệt Office Hours / Pending HITL)
IF OBJECT_ID(N'dbo.appointments', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.appointments (
        id                INT IDENTITY(1,1) PRIMARY KEY,
        student_user_id   INT NULL,
        lecturer_user_id  INT NULL,
        student_name      NVARCHAR(150) NOT NULL,
        student_id        NVARCHAR(40)  NOT NULL DEFAULT N'',
        student_email     NVARCHAR(150) NOT NULL DEFAULT N'',
        lecturer_name     NVARCHAR(150) NOT NULL,
        [date]            NVARCHAR(16)  NOT NULL, -- YYYY-MM-DD
        time_slot         NVARCHAR(10)  NOT NULL, -- HH:MM
        reason            NVARCHAR(MAX) NOT NULL,
        status            NVARCHAR(20)  NOT NULL, -- Approved | Pending | Rejected
        is_office_hours   INT           NOT NULL DEFAULT 0,
        lecturer_note     NVARCHAR(MAX) NOT NULL DEFAULT N'',
        created_at        NVARCHAR(32)  NOT NULL,
        updated_at        NVARCHAR(32)  NOT NULL,
        CONSTRAINT FK_appointments_student  FOREIGN KEY (student_user_id)  REFERENCES dbo.users(id),
        CONSTRAINT FK_appointments_lecturer FOREIGN KEY (lecturer_user_id) REFERENCES dbo.users(id)
    );
    CREATE INDEX IX_appointments_date_status ON dbo.appointments([date], status);
END
GO

-- 4. Bảng phiên trò chuyện bền vững (Chat Sessions)
IF OBJECT_ID(N'dbo.chat_sessions', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.chat_sessions (
        thread_id   NVARCHAR(100) PRIMARY KEY,
        user_id     INT NULL,
        role        NVARCHAR(30)  NOT NULL DEFAULT N'student',
        title       NVARCHAR(200) NOT NULL DEFAULT N'Cuộc trò chuyện mới',
        is_pinned   BIT           NOT NULL DEFAULT 0,
        created_at  NVARCHAR(32)  NOT NULL,
        updated_at  NVARCHAR(32)  NOT NULL,
        CONSTRAINT FK_chat_sessions_users FOREIGN KEY (user_id) REFERENCES dbo.users(id)
    );
END
GO

-- 5. Bảng tin nhắn trò chuyện (Chat Messages)
IF OBJECT_ID(N'dbo.chat_messages', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.chat_messages (
        id                INT IDENTITY(1,1) PRIMARY KEY,
        thread_id         NVARCHAR(100) NOT NULL,
        sender            NVARCHAR(20)  NOT NULL, -- user | assistant
        content           NVARCHAR(MAX) NOT NULL,
        provider          NVARCHAR(100) NOT NULL DEFAULT N'',
        tools_used_json   NVARCHAR(MAX) NOT NULL DEFAULT N'[]',
        attachments_json  NVARCHAR(MAX) NOT NULL DEFAULT N'[]',
        created_at        NVARCHAR(32)  NOT NULL,
        CONSTRAINT FK_chat_messages_sessions FOREIGN KEY (thread_id)
            REFERENCES dbo.chat_sessions(thread_id) ON DELETE CASCADE
    );
    CREATE INDEX IX_chat_messages_thread ON dbo.chat_messages(thread_id);
END
GO

-- 6. Bảng siêu dữ liệu tài liệu RAG (liên kết tới file gốc trong backend/data_raw/ và ChromaDB)
IF OBJECT_ID(N'dbo.rag_documents', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.rag_documents (
        id           INT IDENTITY(1,1) PRIMARY KEY,
        filename     NVARCHAR(255) NOT NULL UNIQUE,
        file_path    NVARCHAR(MAX) NOT NULL DEFAULT N'',
        file_type    NVARCHAR(20)  NOT NULL DEFAULT N'',
        source_type  NVARCHAR(40)  NOT NULL DEFAULT N'local_file', -- upload | web_crawl | web_attachment | local_file
        uploaded_by  NVARCHAR(120) NOT NULL DEFAULT N'Hệ thống',
        size_kb      FLOAT         NOT NULL DEFAULT 0,
        chunk_count  INT           NOT NULL DEFAULT 0,
        used_ocr     BIT           NOT NULL DEFAULT 0,
        updated_at   NVARCHAR(32)  NOT NULL
    );
END
GO

-- 7. Bảng nhật ký Email
IF OBJECT_ID(N'dbo.email_logs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.email_logs (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        direction   NVARCHAR(30)  NOT NULL,
        recipient   NVARCHAR(150) NOT NULL,
        subject     NVARCHAR(255) NOT NULL,
        body        NVARCHAR(MAX) NOT NULL,
        status      NVARCHAR(30)  NOT NULL,
        created_at  NVARCHAR(32)  NOT NULL
    );
END
GO

-- 8. Bảng trạng thái đồng bộ hệ thống (Auto-Crawl web Khoa CNTT)
IF OBJECT_ID(N'dbo.sync_state', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.sync_state (
        [key]       NVARCHAR(80)  PRIMARY KEY,
        value       NVARCHAR(MAX) NOT NULL,
        updated_at  NVARCHAR(32)  NOT NULL
    );
END
GO

-- 9. Bảng mã xác nhận đặt lại mật khẩu qua Email (OTP hiệu lực 10 phút)
IF OBJECT_ID(N'dbo.password_reset_codes', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.password_reset_codes (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        user_id     INT           NOT NULL,
        email       NVARCHAR(150) NOT NULL,
        code_hash   NVARCHAR(128) NOT NULL,
        expires_at  NVARCHAR(32)  NOT NULL,
        used        BIT           NOT NULL DEFAULT 0,
        attempts    INT           NOT NULL DEFAULT 0,
        created_at  NVARCHAR(32)  NOT NULL,
        CONSTRAINT FK_password_reset_user FOREIGN KEY (user_id) REFERENCES dbo.users(id) ON DELETE CASCADE
    );
    CREATE INDEX IX_password_reset_email ON dbo.password_reset_codes(email);
END
GO

-- ==============================================================================
-- NẠP DỮ LIỆU MẪU BAN ĐẦU (Mật khẩu băm sẽ được tự khởi tạo khi chạy Backend: ntu123456)
-- Quy ước email:
--   - Quản trị Khoa & Giảng viên : đuôi @ntu.edu.vn
--   - Sinh viên Khoa CNTT        : đuôi cntt@ntu.edu.vn
-- ==============================================================================
IF NOT EXISTS (SELECT 1 FROM dbo.users)
BEGIN
    DECLARE @now NVARCHAR(32) = CONVERT(NVARCHAR(19), GETDATE(), 120);
    INSERT INTO dbo.users (username, full_name, email, password_hash, role, student_id, department, created_at)
    VALUES
        (N'admin_khoa', N'Quản trị Khoa CNTT', N'quantrikhoa@ntu.edu.vn',  N'', N'admin',    N'',         N'Văn phòng Khoa CNTT (NDN.701 - Tầng 7 Nhà Đa năng)', @now),
        (N'gv_thuthuy', N'Phạm Thị Thu Thúy',  N'thuthuy@ntu.edu.vn',      N'', N'lecturer', N'',         N'Trưởng khoa; Tiến sĩ/Giảng viên chính; Chủ nhiệm CTĐT Công nghệ thông tin — Khoa học máy tính', @now),
        (N'gv_thanhbc', N'Bùi Chí Thành',      N'thanhbc@ntu.edu.vn',      N'', N'lecturer', N'',         N'Phó Trưởng khoa; Thạc sĩ/Giảng viên; Nghiên cứu sinh — Công nghệ thông tin', @now),
        (N'gv_anhht',   N'Huỳnh Tuấn Anh',     N'anhht@ntu.edu.vn',        N'', N'lecturer', N'',         N'Thạc sĩ/Giảng viên — Công nghệ thông tin',           @now),
        (N'sv_an65',    N'Nguyễn Văn An',      N'an.nv.65cntt@ntu.edu.vn', N'', N'student',  N'65130001', N'Khoa Công nghệ Thông tin (K65)',                     @now);
END
GO

IF NOT EXISTS (SELECT 1 FROM dbo.office_hours)
BEGIN
    INSERT INTO dbo.office_hours (lecturer_id, lecturer_name, lecturer_email, day_of_week, start_time, end_time, room)
    SELECT u.id, v.lecturer_name, v.lecturer_email, v.day_of_week, v.start_time, v.end_time, v.room
    FROM (VALUES
        (N'Phạm Thị Thu Thúy', N'thuthuy@ntu.edu.vn', 0, N'08:00', N'11:00', N'NDN.702 (Tầng 7 Nhà Đa năng)'),
        (N'Phạm Thị Thu Thúy', N'thuthuy@ntu.edu.vn', 3, N'08:30', N'11:00', N'NDN.702 (Tầng 7 Nhà Đa năng)'),
        (N'Bùi Chí Thành',     N'thanhbc@ntu.edu.vn', 2, N'14:00', N'16:30', N'NDN.702 (Tầng 7 Nhà Đa năng)'),
        (N'Huỳnh Tuấn Anh',    N'anhht@ntu.edu.vn',   1, N'08:00', N'11:00', N'NDN.703 (Tầng 7 Nhà Đa năng)')
    ) AS v(lecturer_name, lecturer_email, day_of_week, start_time, end_time, room)
    LEFT JOIN dbo.users u ON u.email = v.lecturer_email;
END
GO

PRINT N'Khoi tao thanh cong CSDL ThuKyAoKhoaCNTT (9 bang + du lieu thuc Khoa CNTT)!';
GO
