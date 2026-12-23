"""Tầng quản lý cơ sở dữ liệu SQL linh hoạt bằng SQLAlchemy 2.0:
- Mặc định dùng SQLite cục bộ (DATABASE_URL=sqlite:///./app_data.db)
- Đổi 1 dòng DATABASE_URL trong .env để chạy PostgreSQL / MySQL / SQL Server.
Quản lý: Users, Office Hours, Appointments (HITL + Google Calendar), Chat History bền vững,
RAG Documents, Email Logs và Sync State.
"""

from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote, urlencode

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.models import (
    Appointment,
    Base,
    ChatMessage,
    ChatSession,
    EmailLog,
    OfficeHour,
    PasswordResetCode,
    RagDocument,
    SyncState,
    User,
)
from app.security import (
    generate_otp_code,
    hash_otp_code,
    hash_password,
    validate_ntu_email_and_infer_role,
    verify_otp_code,
    verify_password,
)

DAY_NAMES_VI = {
    0: "Thứ 2",
    1: "Thứ 3",
    2: "Thứ 4",
    3: "Thứ 5",
    4: "Thứ 6",
    5: "Thứ 7",
    6: "Chủ nhật",
}

_HONORIFIC_RE = re.compile(
    r"^(?:thầy|cô|giảng\s+viên|gv\.?|pgs\.?\s*ts\.?|gs\.?\s*ts\.?|ts\.?|ths\.?|mr\.?|ms\.?|dr\.?)\s+",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"^(\d{1,2})\s*[:hgH]\s*(\d{0,2})$")

_ENGINE: Engine | None = None
_SESSION_FACTORY: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Khởi tạo (lazy singleton) SQLAlchemy Engine theo DATABASE_URL."""
    global _ENGINE, _SESSION_FACTORY
    if _ENGINE is None:
        db_url = settings.resolved_database_url
        connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        _ENGINE = create_engine(db_url, connect_args=connect_args, future=True)
        _SESSION_FACTORY = sessionmaker(bind=_ENGINE, expire_on_commit=False, future=True)
    return _ENGINE


def get_database_backend_info() -> dict[str, str]:
    """Trả về thông tin loại SQL backend đang sử dụng (ẩn mật khẩu nếu có)."""
    engine = get_engine()
    url = engine.url
    safe_url = url.render_as_string(hide_password=True)
    return {
        "dialect": url.get_backend_name(),
        "url": safe_url,
    }


@contextmanager
def get_session() -> Iterator[Session]:
    """Context manager cung cấp SQLAlchemy Session tự động commit/rollback."""
    get_engine()
    assert _SESSION_FACTORY is not None
    session = _SESSION_FACTORY()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_lecturer_name(name: str) -> str:
    """Loại bỏ danh xưng ('Thầy', 'Cô', 'TS.', 'ThS.', 'GV.') để khớp chính xác tên giảng viên."""
    cleaned = " ".join(name.strip().split())
    while True:
        updated = _HONORIFIC_RE.sub("", cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned


def normalize_time_slot(raw: str) -> str:
    """Chuẩn hóa khung giờ (vd: '9:00', '9h', '9h30', '14:00') về định dạng chuẩn 'HH:MM'."""
    val = raw.strip()
    m = _TIME_RE.match(val)
    if not m:
        raise ValueError(f"Định dạng giờ không hợp lệ: '{raw}'. Vui lòng dùng dạng HH:MM (ví dụ: 09:00 hoặc 14:30).")
    hour = int(m.group(1))
    minute = int(m.group(2)) if m.group(2) else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Giờ hẹn ngoài phạm vi hợp lệ: '{raw}'.")
    return f"{hour:02d}:{minute:02d}"


def normalize_date_str(raw: str) -> str:
    """Kiểm tra và chuẩn hóa ngày hẹn về định dạng YYYY-MM-DD."""
    val = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(val, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Định dạng ngày không hợp lệ: '{raw}'. Vui lòng dùng YYYY-MM-DD (ví dụ: 2026-12-18).")


def build_google_calendar_url(appt: dict[str, Any]) -> str:
    """Tạo đường link 'Thêm vào Google Calendar' trực tiếp cho lịch hẹn."""
    try:
        start_dt = datetime.strptime(f"{appt['date']} {appt['time_slot']}", "%Y-%m-%d %H:%M")
        end_dt = start_dt + timedelta(hours=1)
        dates_param = f"{start_dt.strftime('%Y%m%dT%H%M00')}/{end_dt.strftime('%Y%m%dT%H%M00')}"
    except ValueError:
        return ""

    params = {
        "action": "TEMPLATE",
        "text": f"Lịch hẹn Khoa CNTT: {appt['student_name']} - {appt['lecturer_name']}",
        "dates": dates_param,
        "details": (
            f"Lý do: {appt['reason']}\n"
            f"Trạng thái: {appt['status']}\n"
            f"Ghi chú: {appt.get('lecturer_note') or 'Đặt qua Thư ký ảo Khoa CNTT (ĐH Nha Trang)'}"
        ),
        "location": "Tầng 7 Nhà Đa năng (NDN) - Khoa Công nghệ Thông tin - Trường Đại học Nha Trang",
        "ctz": "Asia/Ho_Chi_Minh",
    }
    return f"https://calendar.google.com/calendar/render?{urlencode(params)}"


def build_ics_content(appt: dict[str, Any]) -> str:
    """Tạo nội dung file lịch chuẩn .ics để nhập nhanh vào Google Calendar / Outlook."""
    start_dt = datetime.strptime(f"{appt['date']} {appt['time_slot']}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(hours=1)
    summary = f"Lich hen Khoa CNTT: {appt['student_name']} - {appt['lecturer_name']}"
    description = f"Ly do: {appt['reason']} | Trang thai: {appt['status']}"
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Thu Ky Ao Khoa CNTT NTU//VI\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:ntu-cntt-appt-{appt['id']}@ntu.edu.vn\r\n"
        f"DTSTART;TZID=Asia/Ho_Chi_Minh:{start_dt.strftime('%Y%m%dT%H%M00')}\r\n"
        f"DTEND;TZID=Asia/Ho_Chi_Minh:{end_dt.strftime('%Y%m%dT%H%M00')}\r\n"
        f"SUMMARY:{summary}\r\n"
        f"DESCRIPTION:{description}\r\n"
        "LOCATION:Tang 7 Nha Da nang (NDN) - Khoa CNTT - Dai hoc Nha Trang\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


def _user_to_dict(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "username": u.username,
        "full_name": u.full_name,
        "email": u.email,
        "role": u.role,
        "student_id": u.student_id,
        "department": u.department,
        "created_at": u.created_at,
    }


def _appt_to_dict(a: Appointment) -> dict[str, Any]:
    day_name = ""
    try:
        dt = datetime.strptime(a.date, "%Y-%m-%d")
        day_name = DAY_NAMES_VI.get(dt.weekday(), "")
    except ValueError:
        day_name = ""

    item = {
        "id": a.id,
        "student_user_id": a.student_user_id,
        "lecturer_user_id": a.lecturer_user_id,
        "student_name": a.student_name,
        "student_id": a.student_id,
        "student_email": a.student_email,
        "lecturer_name": a.lecturer_name,
        "date": a.date,
        "day_name": day_name,
        "time_slot": a.time_slot,
        "reason": a.reason,
        "status": a.status,
        "is_office_hours": a.is_office_hours,
        "lecturer_note": a.lecturer_note,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }
    item["google_calendar_url"] = build_google_calendar_url(item) if a.status == "Approved" else ""
    item["ics_url"] = f"/api/appointments/{item['id']}/ics" if a.status == "Approved" else ""
    return item


def _rag_doc_to_dict(d: RagDocument) -> dict[str, Any]:
    is_downloadable = d.filename.lower().endswith((".pdf", ".docx", ".doc", ".txt", ".md"))
    return {
        "id": d.id,
        "filename": d.filename,
        "file_path": d.file_path,
        "file_type": d.file_type,
        "source_type": d.source_type,
        "uploaded_by": d.uploaded_by,
        "size_kb": d.size_kb,
        "chunk_count": d.chunk_count,
        "used_ocr": d.used_ocr,
        "updated_at": d.updated_at,
        "download_url": f"/api/files/download?file={quote(d.filename)}" if is_downloadable else "",
    }


def _ensure_compatible_columns(engine: Engine) -> None:
    """Tự động bổ sung các cột mới nếu nâng cấp từ CSDL cũ."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    is_mssql = engine.url.get_backend_name() == "mssql"

    migrations: list[tuple[str, str, str]] = [
        ("office_hours", "lecturer_id", "INT NULL" if is_mssql else "INTEGER"),
        ("appointments", "student_user_id", "INT NULL" if is_mssql else "INTEGER"),
        ("appointments", "lecturer_user_id", "INT NULL" if is_mssql else "INTEGER"),
        ("users", "password_hash", "NVARCHAR(255) NOT NULL DEFAULT N''" if is_mssql else "TEXT NOT NULL DEFAULT ''"),
        ("chat_sessions", "is_pinned", "BIT NOT NULL DEFAULT 0" if is_mssql else "INTEGER NOT NULL DEFAULT 0"),
    ]
    with engine.begin() as conn:
        for table_name, col_name, col_type in migrations:
            if table_name in existing_tables:
                cols = {c["name"] for c in inspector.get_columns(table_name)}
                if col_name not in cols:
                    add_kw = "ADD" if is_mssql else "ADD COLUMN"
                    conn.execute(text(f"ALTER TABLE {table_name} {add_kw} {col_name} {col_type}"))


def init_db() -> None:
    """Khởi tạo toàn bộ bảng SQLAlchemy, nâng cấp cột cũ nếu có và nạp tài khoản & lịch Office Hours mẫu."""
    engine = get_engine()
    _ensure_compatible_columns(engine)
    Base.metadata.create_all(bind=engine)

    now = _now_iso()
    default_pw_hash = hash_password("ntu123456")

    with get_session() as session:
        # 1. Đảm bảo có đủ 3 vai trò mặc định với thông tin thực tế Khoa CNTT (Tầng 7 Nhà Đa năng - NDN)
        required_users = [
            (
                "admin_khoa",
                "Quản trị Khoa CNTT",
                "quantrikhoa@ntu.edu.vn",
                "admin",
                "",
                "Văn phòng Khoa CNTT (NDN.701 - Tầng 7 Nhà Đa năng)",
            ),
            (
                "gv_thuthuy",
                "Phạm Thị Thu Thúy",
                "thuthuy@ntu.edu.vn",
                "lecturer",
                "",
                "Trưởng khoa; Tiến sĩ/Giảng viên chính; Chủ nhiệm CTĐT Công nghệ thông tin — Khoa học máy tính",
            ),
            (
                "gv_thanhbc",
                "Bùi Chí Thành",
                "thanhbc@ntu.edu.vn",
                "lecturer",
                "",
                "Phó Trưởng khoa; Thạc sĩ/Giảng viên; Nghiên cứu sinh — Công nghệ thông tin",
            ),
            (
                "gv_anhht",
                "Huỳnh Tuấn Anh",
                "anhht@ntu.edu.vn",
                "lecturer",
                "",
                "Thạc sĩ/Giảng viên — Công nghệ thông tin",
            ),
            (
                "gv_test_hao",
                "Trần Minh Hoàng",
                "haontt6262@gmail.com",
                "lecturer",
                "",
                "Giảng viên kiểm thử Email — Công nghệ thông tin",
            ),
            (
                "sv_an65",
                "Nguyễn Văn An",
                "an.nv.65cntt@ntu.edu.vn",
                "student",
                "65130001",
                "Khoa Công nghệ Thông tin (K65)",
            ),
        ]

        for username, full_name, email, role, sid, dept in required_users:
            existing = session.scalar(select(User).where(func.lower(User.email) == email.lower()))
            if existing is None:
                session.add(
                    User(
                        username=username,
                        full_name=full_name,
                        email=email,
                        password_hash=default_pw_hash,
                        role=role,
                        student_id=sid,
                        department=dept,
                        created_at=now,
                    )
                )
            else:
                if not existing.password_hash:
                    existing.password_hash = default_pw_hash
                if email == "quantrikhoa@ntu.edu.vn":
                    existing.department = dept

        # Gán mật khẩu mặc định cho bất kỳ tài khoản cũ nào chưa có password_hash
        for u in session.scalars(select(User).where(User.password_hash == "")).all():
            u.password_hash = default_pw_hash
        session.flush()

        lecturers = {
            u.email.lower(): u.id
            for u in session.scalars(select(User).where(User.role == "lecturer")).all()
        }

        # 2. Seed lịch Office Hours cơ bản tại Tầng 7 Nhà Đa năng (NDN.701 -> NDN.714) nếu bảng đang rỗng
        oh_count = session.scalar(select(func.count(OfficeHour.id))) or 0
        if oh_count == 0:
            seed_slots = [
                ("Phạm Thị Thu Thúy", "thuthuy@ntu.edu.vn", 0, "08:00", "11:00", "NDN.702 (Tầng 7 Nhà Đa năng)"),
                ("Phạm Thị Thu Thúy", "thuthuy@ntu.edu.vn", 3, "08:30", "11:00", "NDN.702 (Tầng 7 Nhà Đa năng)"),
                ("Bùi Chí Thành", "thanhbc@ntu.edu.vn", 2, "14:00", "16:30", "NDN.702 (Tầng 7 Nhà Đa năng)"),
                ("Huỳnh Tuấn Anh", "anhht@ntu.edu.vn", 1, "08:00", "11:00", "NDN.703 (Tầng 7 Nhà Đa năng)"),
            ]
            for name, email, dow, start_t, end_t, room in seed_slots:
                session.add(
                    OfficeHour(
                        lecturer_id=lecturers.get(email.lower()),
                        lecturer_name=name,
                        lecturer_email=email,
                        day_of_week=dow,
                        start_time=start_t,
                        end_time=end_t,
                        room=room,
                    )
                )
        else:
            orphan_oh = session.scalars(select(OfficeHour).where(OfficeHour.lecturer_id.is_(None))).all()
            for slot in orphan_oh:
                slot.lecturer_id = lecturers.get(slot.lecturer_email.lower())

        # Đảm bảo giảng viên ảo kiểm thử email (haontt6262@gmail.com) luôn có lịch tiếp sinh viên tại NDN.714
        test_lec = session.scalar(
            select(User).where(func.lower(User.email) == "haontt6262@gmail.com")
        )
        if test_lec is not None:
            existing_test_oh = session.scalars(
                select(OfficeHour).where(func.lower(OfficeHour.lecturer_email) == "haontt6262@gmail.com")
            ).all()
            if not existing_test_oh:
                for dow, st_t, en_t in ((0, "09:00", "11:30"), (3, "14:00", "16:30")):
                    session.add(
                        OfficeHour(
                            lecturer_id=test_lec.id,
                            lecturer_name=test_lec.full_name,
                            lecturer_email=test_lec.email,
                            day_of_week=dow,
                            start_time=st_t,
                            end_time=en_t,
                            room="NDN.714 (Tầng 7 Nhà Đa năng)",
                        )
                    )


_LEGACY_FAKE_EMAILS = {"khoatv@ntu.edu.vn", "tamltm@ntu.edu.vn", "baopq@ntu.edu.vn"}


def sync_real_faculty_personnel(personnel: list[dict[str, Any]]) -> int:
    """
    Đồng bộ danh sách giảng viên & chuyên viên thực tế từ https://khoacntt.ntu.edu.vn/giang-vien
    vào bảng users và cập nhật toàn bộ lịch tiếp sinh viên tại Tầng 7 Nhà Đa năng (NDN.701 -> NDN.714).
    """
    init_db()
    now = _now_iso()
    default_pw_hash = hash_password("ntu123456")
    synced_count = 0

    with get_session() as session:
        # 1. Dọn sạch 3 tài khoản giảng viên giả lập cũ (nếu còn trong CSDL)
        fake_users = session.scalars(
            select(User).where(func.lower(User.email).in_(_LEGACY_FAKE_EMAILS))
        ).all()
        if fake_users:
            fake_ids = [u.id for u in fake_users]
            fake_names = {u.full_name.lower() for u in fake_users}
            for oh in session.scalars(
                select(OfficeHour).where(
                    (OfficeHour.lecturer_id.in_(fake_ids))
                    | (func.lower(OfficeHour.lecturer_email).in_(_LEGACY_FAKE_EMAILS))
                )
            ).all():
                session.delete(oh)
            for ap in session.scalars(select(Appointment)).all():
                if ap.lecturer_user_id in fake_ids or ap.lecturer_name.lower() in fake_names:
                    session.delete(ap)
            for cs in session.scalars(select(ChatSession).where(ChatSession.user_id.in_(fake_ids))).all():
                cs.user_id = None
            for u in fake_users:
                session.delete(u)
            session.flush()

        # 2. Upsert toàn bộ nhân sự thật của Khoa CNTT
        email_to_user: dict[str, User] = {}
        for item in personnel:
            email = item["email"].strip().lower()
            existing = session.scalar(select(User).where(func.lower(User.email) == email))
            if existing is None:
                base_uname = item["username"]
                uname = base_uname
                suffix = 1
                while session.scalar(select(User).where(User.username == uname)) is not None:
                    uname = f"{base_uname}_{suffix}"
                    suffix += 1
                user_obj = User(
                    username=uname,
                    full_name=item["full_name"],
                    email=email,
                    password_hash=default_pw_hash,
                    role=item["role"],
                    student_id="",
                    department=item["department"],
                    created_at=now,
                )
                session.add(user_obj)
                session.flush()
            else:
                existing.full_name = item["full_name"]
                existing.department = item["department"]
                if not existing.password_hash:
                    existing.password_hash = default_pw_hash
                user_obj = existing

            email_to_user[email] = user_obj
            synced_count += 1

        # 3. Làm mới bảng office_hours theo danh sách giảng viên thực tế (giữ nguyên giảng viên kiểm thử haontt6262@gmail.com)
        for old_oh in session.scalars(
            select(OfficeHour).where(func.lower(OfficeHour.lecturer_email) != "haontt6262@gmail.com")
        ).all():
            session.delete(old_oh)
        session.flush()

        for item in personnel:
            if item["role"] != "lecturer":
                continue
            email = item["email"].strip().lower()
            user_obj = email_to_user[email]
            for slot in item.get("office_hours", []):
                session.add(
                    OfficeHour(
                        lecturer_id=user_obj.id,
                        lecturer_name=item["full_name"],
                        lecturer_email=email,
                        day_of_week=int(slot["day_of_week"]),
                        start_time=slot["start_time"],
                        end_time=slot["end_time"],
                        room=slot["room"],
                    )
                )

    return synced_count


# === AUTH & USERS CRUD ===
def authenticate_user(email: str, password: str) -> dict[str, Any]:
    """Xác thực email trường NTU + mật khẩu băm PBKDF2."""
    is_valid, inferred, err = validate_ntu_email_and_infer_role(email)
    if not is_valid:
        raise ValueError(err)

    norm_email = email.strip().lower()
    with get_session() as session:
        user = session.scalar(select(User).where(func.lower(User.email) == norm_email))
        if user is None or not verify_password(password, user.password_hash):
            raise ValueError("Email hoặc mật khẩu không chính xác.")

        # Đảm bảo tính nhất quán giữa đuôi email và vai trò
        if user.role == "student" and inferred != "student":
            raise ValueError("Tài khoản sinh viên phải dùng email đuôi cntt@ntu.edu.vn.")
        if user.role in {"lecturer", "admin"} and inferred != "staff":
            raise ValueError("Tài khoản giảng viên / quản trị phải dùng email đuôi @ntu.edu.vn.")

        return _user_to_dict(user)


def register_student_user(
    email: str,
    password: str,
    full_name: str,
    student_id: str = "",
) -> dict[str, Any]:
    """Đăng ký tài khoản mới dành riêng cho Sinh viên Khoa CNTT (bắt buộc đuôi cntt@ntu.edu.vn)."""
    is_valid, inferred, err = validate_ntu_email_and_infer_role(email)
    if not is_valid:
        raise ValueError(err)
    if inferred != "student":
        raise ValueError(
            "Chỉ sinh viên Khoa CNTT (email đuôi cntt@ntu.edu.vn) được tự đăng ký. "
            "Tài khoản Giảng viên và Quản trị Khoa do Khoa cấp."
        )
    if len(password.strip()) < 6:
        raise ValueError("Mật khẩu phải có ít nhất 6 ký tự.")

    norm_email = email.strip().lower()
    base_username = norm_email.split("@", 1)[0].replace(".", "_")[:60]

    with get_session() as session:
        exists = session.scalar(select(User).where(func.lower(User.email) == norm_email))
        if exists is not None:
            raise ValueError("Email này đã được đăng ký trong hệ thống.")

        username = base_username
        suffix = 1
        while session.scalar(select(User).where(User.username == username)) is not None:
            username = f"{base_username}_{suffix}"
            suffix += 1

        user = User(
            username=username,
            full_name=full_name.strip(),
            email=norm_email,
            password_hash=hash_password(password),
            role="student",
            student_id=student_id.strip(),
            department="Khoa Công nghệ Thông tin",
            created_at=_now_iso(),
        )
        session.add(user)
        session.flush()
        return _user_to_dict(user)


def create_password_reset_code(email: str, ttl_minutes: int = 10) -> tuple[dict[str, Any], str, str]:
    """Tạo mã xác nhận 6 chữ số (OTP) đặt lại mật khẩu cho tài khoản email trường NTU."""
    is_valid, _, err = validate_ntu_email_and_infer_role(email)
    if not is_valid:
        raise ValueError(err)

    norm_email = email.strip().lower()
    with get_session() as session:
        user = session.scalar(select(User).where(func.lower(User.email) == norm_email))
        if user is None:
            raise ValueError("Không tìm thấy tài khoản với địa chỉ email này trong hệ thống Khoa CNTT.")

        # Vô hiệu hóa các mã cũ chưa sử dụng của cùng tài khoản
        old_codes = session.scalars(
            select(PasswordResetCode).where(
                PasswordResetCode.user_id == user.id,
                PasswordResetCode.used == False,  # noqa: E712
            )
        ).all()
        for item in old_codes:
            item.used = True

        code = generate_otp_code()
        now_dt = datetime.now()
        expires_at = (now_dt + timedelta(minutes=ttl_minutes)).isoformat(timespec="seconds")
        record = PasswordResetCode(
            user_id=user.id,
            email=norm_email,
            code_hash=hash_otp_code(norm_email, code),
            expires_at=expires_at,
            used=False,
            attempts=0,
            created_at=now_dt.isoformat(timespec="seconds"),
        )
        session.add(record)
        session.flush()
        return _user_to_dict(user), code, expires_at


def verify_and_reset_password(email: str, code: str, new_password: str) -> dict[str, Any]:
    """Kiểm tra mã OTP 6 chữ số và cập nhật mật khẩu mới vào SQL."""
    is_valid, _, err = validate_ntu_email_and_infer_role(email)
    if not is_valid:
        raise ValueError(err)

    clean_code = re.sub(r"\s+", "", code or "")
    if len(clean_code) != 6 or not clean_code.isdigit():
        raise ValueError("Mã xác nhận phải gồm đúng 6 chữ số.")

    if len(new_password.strip()) < 6:
        raise ValueError("Mật khẩu mới phải có ít nhất 6 ký tự.")

    norm_email = email.strip().lower()
    with get_session() as session:
        user = session.scalar(select(User).where(func.lower(User.email) == norm_email))
        if user is None:
            raise ValueError("Không tìm thấy tài khoản với địa chỉ email này.")

        record = session.scalar(
            select(PasswordResetCode)
            .where(
                PasswordResetCode.user_id == user.id,
                PasswordResetCode.used == False,  # noqa: E712
            )
            .order_by(PasswordResetCode.id.desc())
            .limit(1)
        )
        if record is None:
            raise ValueError("Chưa có mã xác nhận hợp lệ. Vui lòng yêu cầu gửi mã mới.")

        try:
            exp_dt = datetime.fromisoformat(record.expires_at)
        except ValueError:
            exp_dt = datetime.min

        if datetime.now() > exp_dt:
            record.used = True
            session.flush()
            raise ValueError("Mã xác nhận đã hết hạn (quá 10 phút). Vui lòng yêu cầu gửi lại mã mới.")

        if record.attempts >= 5:
            record.used = True
            session.flush()
            raise ValueError("Bạn đã nhập sai mã quá 5 lần. Vui lòng yêu cầu gửi lại mã mới.")

        if not verify_otp_code(norm_email, clean_code, record.code_hash):
            record.attempts += 1
            remaining = max(0, 5 - record.attempts)
            if remaining == 0:
                record.used = True
                session.flush()
                raise ValueError("Mã xác nhận không đúng và đã bị khóa do nhập sai quá 5 lần. Vui lòng yêu cầu gửi lại mã mới.")
            session.flush()
            raise ValueError(f"Mã xác nhận không chính xác (còn {remaining} lần thử).")

        user.password_hash = hash_password(new_password)
        record.used = True
        session.flush()
        return _user_to_dict(user)


def change_user_password(user_id: int, current_password: str, new_password: str) -> dict[str, Any]:
    """Đổi mật khẩu cho người dùng đã đăng nhập sau khi xác minh mật khẩu hiện tại."""
    if len(new_password.strip()) < 6:
        raise ValueError("Mật khẩu mới phải có ít nhất 6 ký tự.")
    if current_password == new_password:
        raise ValueError("Mật khẩu mới không được trùng với mật khẩu hiện tại.")

    with get_session() as session:
        user = session.get(User, user_id)
        if user is None:
            raise ValueError("Không tìm thấy tài khoản người dùng.")
        if not verify_password(current_password, user.password_hash):
            raise ValueError("Mật khẩu hiện tại không chính xác.")

        user.password_hash = hash_password(new_password)
        session.flush()
        return _user_to_dict(user)


def list_users(role: str | None = None) -> list[dict[str, Any]]:
    with get_session() as session:
        stmt = select(User).order_by(User.role.asc(), User.id.asc())
        if role:
            stmt = stmt.where(User.role == role)
        users = session.scalars(stmt).all()
    return [_user_to_dict(u) for u in users]


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    with get_session() as session:
        user = session.get(User, user_id)
    return _user_to_dict(user) if user else None


# === OFFICE HOURS & APPOINTMENTS CRUD ===
def list_office_hours(lecturer_name: str | None = None) -> list[dict[str, Any]]:
    clean_name = normalize_lecturer_name(lecturer_name) if lecturer_name else ""
    with get_session() as session:
        stmt = select(OfficeHour).order_by(OfficeHour.lecturer_name, OfficeHour.day_of_week, OfficeHour.start_time)
        if clean_name:
            stmt = stmt.where(func.lower(OfficeHour.lecturer_name).like(f"%{clean_name.lower()}%"))
        rows = session.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "lecturer_id": r.lecturer_id,
            "lecturer_name": r.lecturer_name,
            "lecturer_email": r.lecturer_email,
            "day_of_week": r.day_of_week,
            "day_name": DAY_NAMES_VI.get(r.day_of_week, ""),
            "start_time": r.start_time,
            "end_time": r.end_time,
            "room": r.room,
        }
        for r in rows
    ]


def is_within_office_hours(lecturer_name: str, date_str: str, time_slot: str) -> tuple[bool, str, str, int | None, str]:
    """
    Kiểm tra ngày (YYYY-MM-DD) và giờ (HH:MM) có nằm trong khung Office Hours gợi ý của giảng viên không.
    Returns: (is_inside, room, canonical_lecturer_name, lecturer_user_id, lecturer_email)
    """
    norm_date = normalize_date_str(date_str)
    norm_time = normalize_time_slot(time_slot)
    dt = datetime.strptime(norm_date, "%Y-%m-%d")
    dow = dt.weekday()
    slots = list_office_hours(lecturer_name)
    canonical = slots[0]["lecturer_name"] if slots else normalize_lecturer_name(lecturer_name)
    lecturer_uid = slots[0]["lecturer_id"] if slots else None
    lecturer_email = str(slots[0]["lecturer_email"]) if slots else ""
    default_room = str(slots[0]["room"]) if slots else "Tầng 7 Nhà Đa năng (NDN)"

    if not lecturer_uid or not lecturer_email:
        with get_session() as session:
            u = session.scalar(
                select(User).where(
                    User.role == "lecturer",
                    func.lower(User.full_name).like(f"%{canonical.lower()}%"),
                )
            )
            if u is not None:
                canonical = u.full_name
                lecturer_uid = u.id
                lecturer_email = u.email

    for slot in slots:
        if slot["day_of_week"] == dow and slot["start_time"] <= norm_time < slot["end_time"]:
            return (
                True,
                str(slot["room"]),
                str(slot["lecturer_name"]),
                slot["lecturer_id"],
                str(slot["lecturer_email"]) or lecturer_email,
            )
    return False, default_room, str(canonical), lecturer_uid, lecturer_email


_GENERIC_EMPTY_REASONS = {
    "",
    "trao đổi",
    "trao doi",
    "gặp giảng viên",
    "gặp thầy",
    "gặp cô",
    "xin gặp",
    "hẹn gặp",
    "đặt lịch",
    "đặt lịch hẹn",
    "lịch hẹn",
    "hỏi bài",
    "tư vấn",
    "công việc",
    "học tập",
    "không có",
    "chưa có",
    "chưa rõ",
    "không rõ",
    "none",
    "null",
    "n/a",
    "unknown",
}

_SAMPLE_COURSES = (
    "Cơ sở dữ liệu",
    "Lập trình hướng đối tượng",
    "Trí tuệ nhân tạo",
    "Phát triển ứng dụng Web",
    "Mạng máy tính",
    "Cấu trúc dữ liệu và giải thuật",
    "Phân tích và thiết kế hệ thống",
    "An toàn và bảo mật thông tin",
)
_SAMPLE_CLASSROOMS = ("G6.201", "G6.203", "G6.301", "G6.304", "NDN.502", "NDN.504")


def is_meaningful_appointment_reason(raw_reason: str | None) -> bool:
    """Kiểm tra sinh viên đã cung cấp lý do/nội dung trao đổi cụ thể hay chưa (Tình huống 8)."""
    if not raw_reason:
        return False
    cleaned = re.sub(r"[.!,;:\"'“”‘’?]+", " ", raw_reason.strip().lower())
    cleaned = " ".join(cleaned.split())
    if len(cleaned) < 5 or cleaned in _GENERIC_EMPTY_REASONS:
        return False
    # Chặn câu mẫu rỗng không có chủ đề cụ thể
    stripped_prefix = re.sub(
        r"^(?:chào\s+thầy/cô[^,]*,?\s*)?(?:em\s+)?(?:kính\s+)?(?:xin\s+)?(?:phép\s+)?(?:đặt\s+lịch(?:\s+hẹn)?|hẹn\s+gặp|gặp\s+thầy|gặp\s+cô|gặp\s+giảng\s+viên)\s*(?:để\s*)?",
        "",
        cleaned,
    ).strip()
    if not stripped_prefix or stripped_prefix in _GENERIC_EMPTY_REASONS or len(stripped_prefix) < 4:
        return False
    return True


def validate_working_hours(norm_date: str, norm_time: str) -> tuple[bool, str]:
    """
    Kiểm tra thời gian hẹn theo quy định tiếp sinh viên của Khoa CNTT (Tình huống 4 & 5):
    - Không được đặt lùi vào thời điểm đã qua.
    - Chỉ tiếp sinh viên trong giờ hành chính Thứ 2 – Thứ 6: Sáng 07:30–11:30, Chiều 13:30–17:00.
    """
    appt_dt = datetime.strptime(f"{norm_date} {norm_time}", "%Y-%m-%d %H:%M")
    now_dt = datetime.now()
    if appt_dt < now_dt - timedelta(minutes=5):
        return (
            False,
            f"Thời điểm {norm_date} lúc {norm_time} đã qua so với hiện tại ({now_dt.strftime('%Y-%m-%d %H:%M')}).",
        )

    dow = appt_dt.weekday()
    if dow >= 5:
        return (
            False,
            f"Ngày {norm_date} ({DAY_NAMES_VI[dow]}) là ngày nghỉ cuối tuần. "
            "Theo quy định tiếp sinh viên của Khoa CNTT, lịch hẹn chỉ thực hiện từ Thứ 2 đến Thứ 6.",
        )

    in_morning = "07:30" <= norm_time < "11:30"
    in_afternoon = "13:30" <= norm_time < "17:00"
    if "11:30" <= norm_time < "13:30":
        return (
            False,
            f"Khung giờ {norm_time} nằm trong thời gian nghỉ trưa (11:30–13:30). "
            "Quy định giờ hành chính tiếp sinh viên của Khoa CNTT: Sáng 07:30–11:30 và Chiều 13:30–17:00 (Thứ 2 – Thứ 6).",
        )
    if not (in_morning or in_afternoon):
        return (
            False,
            f"Khung giờ {norm_time} nằm ngoài giờ hành chính. "
            "Quy định tiếp sinh viên của Khoa CNTT: từ Thứ 2 đến Thứ 6, Sáng 07:30–11:30 và Chiều 13:30–17:00.",
        )
    return True, ""


def resolve_lecturer_record(lecturer_name: str) -> dict[str, Any] | None:
    """Tìm đúng giảng viên Khoa CNTT theo tên (đã bỏ danh xưng Thầy/Cô/TS./ThS.)."""
    clean = normalize_lecturer_name(lecturer_name).lower()
    if not clean:
        return None
    with get_session() as session:
        exact = session.scalar(
            select(User).where(User.role == "lecturer", func.lower(User.full_name) == clean)
        )
        if exact is not None:
            return _user_to_dict(exact)
        partial = session.scalar(
            select(User).where(User.role == "lecturer", func.lower(User.full_name).like(f"%{clean}%"))
        )
        return _user_to_dict(partial) if partial is not None else None


def get_lecturer_teaching_schedule(lecturer_name: str) -> list[dict[str, Any]]:
    """
    Sinh lịch giảng dạy cố định hằng tuần (3 ca dạy/tuần, không trùng Office Hours) cho giảng viên
    để kiểm tra Tình huống 2 (sinh viên đặt lịch trúng giờ giảng viên đang đứng lớp).
    """
    lec = resolve_lecturer_record(lecturer_name)
    if lec is None:
        return []

    oh_slots = list_office_hours(lec["full_name"])
    oh_periods = {
        (int(s["day_of_week"]), "morning" if str(s["start_time"]) < "12:00" else "afternoon")
        for s in oh_slots
    }

    seed_int = int(hashlib.md5(lec["email"].lower().encode("utf-8")).hexdigest()[:8], 16)
    candidate_blocks = [
        (0, "morning", "07:30", "09:30"),
        (0, "afternoon", "13:30", "15:30"),
        (1, "morning", "09:30", "11:30"),
        (1, "afternoon", "13:30", "15:30"),
        (2, "morning", "07:30", "09:30"),
        (2, "afternoon", "15:00", "17:00"),
        (3, "morning", "09:30", "11:30"),
        (3, "afternoon", "13:30", "15:30"),
        (4, "morning", "07:30", "09:30"),
        (4, "afternoon", "13:30", "15:30"),
    ]
    available_blocks = [b for b in candidate_blocks if (b[0], b[1]) not in oh_periods]

    teaching: list[dict[str, Any]] = []
    used_days: set[int] = set()
    offset = seed_int % max(1, len(available_blocks))
    for idx in range(len(available_blocks)):
        dow, _, st_t, en_t = available_blocks[(offset + idx * 3) % len(available_blocks)]
        if dow in used_days:
            continue
        used_days.add(dow)
        course = _SAMPLE_COURSES[(seed_int + idx) % len(_SAMPLE_COURSES)]
        classroom = _SAMPLE_CLASSROOMS[(seed_int + idx * 2) % len(_SAMPLE_CLASSROOMS)]
        teaching.append(
            {
                "lecturer_name": lec["full_name"],
                "day_of_week": dow,
                "day_name": DAY_NAMES_VI[dow],
                "start_time": st_t,
                "end_time": en_t,
                "course": course,
                "classroom": classroom,
            }
        )
        if len(teaching) >= 3:
            break

    teaching.sort(key=lambda x: (x["day_of_week"], x["start_time"]))
    return teaching


def find_teaching_conflict(lecturer_name: str, norm_date: str, norm_time: str) -> dict[str, Any] | None:
    """Trả về ca giảng dạy nếu thời điểm sinh viên đặt trùng lúc giảng viên đang đứng lớp."""
    dt = datetime.strptime(norm_date, "%Y-%m-%d")
    dow = dt.weekday()
    for block in get_lecturer_teaching_schedule(lecturer_name):
        if block["day_of_week"] == dow and block["start_time"] <= norm_time < block["end_time"]:
            return block
    return None


def suggest_available_slots(
    lecturer_name: str,
    prefer_date: str | None = None,
    limit: int = 3,
    exclude_student_slots: set[tuple[str, str]] | None = None,
) -> list[dict[str, str]]:
    """
    Tìm các khung giờ trống hợp lệ gần nhất của giảng viên (không quá khứ, đúng giờ hành chính T2-T6,
    không trùng tiết giảng dạy và chưa có sinh viên đặt trước). Ưu tiên ngay trong ngày prefer_date (nếu còn)
    và ưu tiên khung giờ tiếp sinh viên cố định (Office Hours).
    """
    lec = resolve_lecturer_record(lecturer_name)
    canonical = lec["full_name"] if lec else normalize_lecturer_name(lecturer_name)
    oh_slots = list_office_hours(canonical)
    default_room = str(oh_slots[0]["room"]) if oh_slots else "Tầng 7 Nhà Đa năng (NDN)"
    teaching = get_lecturer_teaching_schedule(canonical)

    existing_appts = list_appointments(lecturer_name=canonical)
    booked_set = {
        (a["date"], a["time_slot"])
        for a in existing_appts
        if a["status"] in {"Approved", "Pending"}
    }
    if exclude_student_slots:
        booked_set |= exclude_student_slots

    now_dt = datetime.now()
    start_date = now_dt.date()
    prefer_date_norm = ""
    if prefer_date:
        try:
            prefer_date_norm = normalize_date_str(prefer_date)
            parsed_pref = datetime.strptime(prefer_date_norm, "%Y-%m-%d").date()
            if parsed_pref > start_date:
                start_date = parsed_pref
        except ValueError:
            prefer_date_norm = ""

    standard_times = ("08:00", "09:00", "10:00", "14:00", "15:00", "16:00")
    same_day_candidates: list[dict[str, str]] = []
    oh_candidates: list[dict[str, str]] = []
    other_candidates: list[dict[str, str]] = []

    for day_offset in range(0, 15):
        cur_date = start_date + timedelta(days=day_offset)
        dow = cur_date.weekday()
        if dow >= 5:
            continue
        d_str = cur_date.strftime("%Y-%m-%d")
        for t_str in standard_times:
            slot_dt = datetime.strptime(f"{d_str} {t_str}", "%Y-%m-%d %H:%M")
            if slot_dt <= now_dt + timedelta(minutes=10):
                continue
            if (d_str, t_str) in booked_set:
                continue
            if any(b["day_of_week"] == dow and b["start_time"] <= t_str < b["end_time"] for b in teaching):
                continue

            matched_oh = next(
                (s for s in oh_slots if s["day_of_week"] == dow and s["start_time"] <= t_str < s["end_time"]),
                None,
            )
            item = {
                "date": d_str,
                "day_name": DAY_NAMES_VI[dow],
                "time_slot": t_str,
                "room": str(matched_oh["room"]) if matched_oh else default_room,
                "kind": "Khung giờ tiếp SV gợi ý" if matched_oh else "Giờ trống hành chính",
            }
            if prefer_date_norm and d_str == prefer_date_norm:
                same_day_candidates.append(item)
            elif matched_oh:
                oh_candidates.append(item)
            else:
                other_candidates.append(item)

    merged = same_day_candidates + oh_candidates + other_candidates
    return merged[:limit]


def format_suggested_slots(
    lecturer_name: str,
    prefer_date: str | None = None,
    limit: int = 3,
    exclude_student_slots: set[tuple[str, str]] | None = None,
) -> str:
    slots = suggest_available_slots(
        lecturer_name=lecturer_name,
        prefer_date=prefer_date,
        limit=limit,
        exclude_student_slots=exclude_student_slots,
    )
    if not slots:
        return ""
    lines = [
        f"  • {s['day_name']} ({s['date']}) lúc {s['time_slot']} tại {s['room']} [{s['kind']}]"
        for s in slots
    ]
    return "Gợi ý các khung giờ trống hợp lệ gần nhất:\n" + "\n".join(lines)


def list_appointments(
    lecturer_name: str | None = None,
    status: str | None = None,
    date_str: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    ascending: bool = False,
    student_user_id: int | None = None,
    student_name: str | None = None,
    student_email: str | None = None,
) -> list[dict[str, Any]]:
    from sqlalchemy import or_

    with get_session() as session:
        order_clauses = (
            (Appointment.date.asc(), Appointment.time_slot.asc(), Appointment.id.asc())
            if ascending
            else (Appointment.date.desc(), Appointment.time_slot.asc(), Appointment.id.desc())
        )
        stmt = select(Appointment).order_by(*order_clauses)
        if lecturer_name:
            clean = normalize_lecturer_name(lecturer_name).lower()
            stmt = stmt.where(func.lower(Appointment.lecturer_name).like(f"%{clean}%"))
        if status:
            stmt = stmt.where(Appointment.status == status)
        if date_str:
            stmt = stmt.where(Appointment.date == normalize_date_str(date_str))
        if start_date:
            stmt = stmt.where(Appointment.date >= normalize_date_str(start_date))
        if end_date:
            stmt = stmt.where(Appointment.date <= normalize_date_str(end_date))

        student_filters = []
        if student_user_id is not None:
            student_filters.append(Appointment.student_user_id == student_user_id)
        if student_email:
            student_filters.append(func.lower(Appointment.student_email) == student_email.strip().lower())
        if student_name:
            student_filters.append(func.lower(Appointment.student_name) == student_name.strip().lower())
        if student_filters:
            stmt = stmt.where(or_(*student_filters))

        rows = session.scalars(stmt).all()
    return [_appt_to_dict(r) for r in rows]


def get_appointment_by_id(appointment_id: int) -> dict[str, Any] | None:
    with get_session() as session:
        row = session.get(Appointment, appointment_id)
    return _appt_to_dict(row) if row else None


def create_appointment(
    student_name: str,
    lecturer_name: str,
    date_str: str,
    time_slot: str,
    reason: str,
    student_id: str = "",
    student_email: str = "",
    student_user_id: int | None = None,
) -> dict[str, Any]:
    from sqlalchemy import or_

    if not is_meaningful_appointment_reason(reason):
        raise ValueError(
            "Vui lòng bổ sung rõ lý do hoặc nội dung cụ thể muốn trao đổi với giảng viên trước khi đặt lịch hẹn."
        )

    lec_record = resolve_lecturer_record(lecturer_name)
    if lec_record is None:
        raise ValueError(
            f"Không tìm thấy giảng viên '{lecturer_name}' trong danh sách giảng viên Khoa Công nghệ Thông tin."
        )

    norm_date = normalize_date_str(date_str)
    norm_time = normalize_time_slot(time_slot)
    inside_oh, room, canonical_lecturer, lecturer_uid, lecturer_email = is_within_office_hours(
        lec_record["full_name"], norm_date, norm_time
    )

    # Kiểm tra quy định giờ hành chính & thời gian đã qua (Tình huống 4 & 5)
    ok_hours, hours_err = validate_working_hours(norm_date, norm_time)
    if not ok_hours:
        suggestions = format_suggested_slots(canonical_lecturer, prefer_date=norm_date)
        suffix = f"\n{suggestions}" if suggestions else ""
        raise ValueError(f"{hours_err}{suffix}")

    # Kiểm tra trùng lịch giảng dạy trên lớp của giảng viên (Tình huống 2)
    teaching_block = find_teaching_conflict(canonical_lecturer, norm_date, norm_time)
    if teaching_block is not None:
        suggestions = format_suggested_slots(canonical_lecturer, prefer_date=norm_date)
        suffix = f"\n{suggestions}" if suggestions else ""
        raise ValueError(
            f"Giảng viên {canonical_lecturer} đang có lịch giảng dạy học phần "
            f"'{teaching_block['course']}' ({teaching_block['day_name']}, "
            f"{teaching_block['start_time']}–{teaching_block['end_time']} tại phòng {teaching_block['classroom']}) "
            f"nên không thể tiếp sinh viên lúc {norm_time} ngày {norm_date}.{suffix}"
        )

    with get_session() as session:
        # Kiểm tra nhiều sinh viên cùng đặt 1 khung giờ (Tình huống 3 — Ưu tiên người đặt trước)
        conflict = session.scalar(
            select(Appointment).where(
                func.lower(Appointment.lecturer_name).like(f"%{canonical_lecturer.lower()}%"),
                Appointment.date == norm_date,
                Appointment.time_slot == norm_time,
                Appointment.status.in_(["Approved", "Pending"]),
            )
        )
        if conflict is not None:
            suggestions = format_suggested_slots(canonical_lecturer, prefer_date=norm_date)
            suffix = f"\n{suggestions}" if suggestions else ""
            raise ValueError(
                f"Khung giờ {norm_time} ngày {norm_date} của giảng viên {canonical_lecturer} "
                f"đã có người đặt trước (lịch hẹn #{conflict.id} — ưu tiên người đăng ký trước).{suffix}"
            )

        # Kiểm tra chính sinh viên này có bị trùng giờ hẹn với một giảng viên khác không (Tình huống 7)
        st_conds = []
        if student_user_id is not None:
            st_conds.append(Appointment.student_user_id == student_user_id)
        if student_email.strip():
            st_conds.append(func.lower(Appointment.student_email) == student_email.strip().lower())
        if student_name.strip():
            st_conds.append(func.lower(Appointment.student_name) == student_name.strip().lower())

        if st_conds:
            self_conflict = session.scalar(
                select(Appointment).where(
                    or_(*st_conds),
                    Appointment.date == norm_date,
                    Appointment.time_slot == norm_time,
                    Appointment.status.in_(["Approved", "Pending"]),
                )
            )
            if self_conflict is not None:
                suggestions = format_suggested_slots(
                    canonical_lecturer,
                    prefer_date=norm_date,
                    exclude_student_slots={(norm_date, norm_time)},
                )
                suffix = f"\n{suggestions}" if suggestions else ""
                raise ValueError(
                    f"Bạn đã có lịch hẹn #{self_conflict.id} với giảng viên {self_conflict.lecturer_name} "
                    f"vào cùng thời điểm {norm_time} ngày {norm_date}, vui lòng chọn khung giờ khác để gặp nhiều giảng viên.{suffix}"
                )

        # Mọi lịch hẹn sinh viên đặt đều vào trạng thái Chờ duyệt (Pending) cho tới khi giảng viên xác nhận
        status = "Pending"
        now = _now_iso()

        appt = Appointment(
            student_user_id=student_user_id,
            lecturer_user_id=lecturer_uid,
            student_name=student_name.strip(),
            student_id=student_id.strip(),
            student_email=student_email.strip(),
            lecturer_name=canonical_lecturer,
            date=norm_date,
            time_slot=norm_time,
            reason=reason.strip(),
            status=status,
            is_office_hours=1 if inside_oh else 0,
            lecturer_note="",
            created_at=now,
            updated_at=now,
        )
        session.add(appt)
        session.flush()
        result = _appt_to_dict(appt)
        result["lecturer_email"] = lecturer_email
        result["room"] = room
        return result


def review_appointment(
    appointment_id: int,
    decision: str,
    lecturer_note: str = "",
) -> dict[str, Any] | None:
    if decision not in {"Approved", "Rejected"}:
        raise ValueError("Trạng thái duyệt phải là 'Approved' hoặc 'Rejected'.")

    with get_session() as session:
        appt = session.get(Appointment, appointment_id)
        if appt is None:
            return None
        appt.status = decision
        appt.lecturer_note = lecturer_note.strip()
        appt.updated_at = _now_iso()
        session.flush()
        return _appt_to_dict(appt)


# === PERSISTENT CHAT SESSIONS & MESSAGES CRUD ===
def ensure_chat_session(
    thread_id: str,
    role: str = "student",
    user_id: int | None = None,
    first_message_preview: str = "",
) -> dict[str, Any]:
    now = _now_iso()
    title = (first_message_preview.strip()[:70] or "Cuộc trò chuyện mới").replace("\n", " ")
    with get_session() as session:
        sess = session.get(ChatSession, thread_id)
        if sess is None:
            sess = ChatSession(
                thread_id=thread_id,
                user_id=user_id,
                role=role,
                title=title,
                created_at=now,
                updated_at=now,
            )
            session.add(sess)
        else:
            sess.role = role
            if user_id is not None:
                sess.user_id = user_id
            sess.updated_at = now
        session.flush()
        return {
            "thread_id": sess.thread_id,
            "user_id": sess.user_id,
            "role": sess.role,
            "title": sess.title,
            "created_at": sess.created_at,
            "updated_at": sess.updated_at,
        }


def append_chat_message(
    thread_id: str,
    sender: str,
    content: str,
    provider: str = "",
    tools_used: list[str] | None = None,
    attachments: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with get_session() as session:
        msg = ChatMessage(
            thread_id=thread_id,
            sender=sender,
            content=content,
            provider=provider,
            tools_used_json=json.dumps(tools_used or [], ensure_ascii=False),
            attachments_json=json.dumps(attachments or [], ensure_ascii=False),
            created_at=now,
        )
        session.add(msg)
        sess = session.get(ChatSession, thread_id)
        if sess is not None:
            sess.updated_at = now
        session.flush()
        return {
            "id": msg.id,
            "thread_id": msg.thread_id,
            "sender": msg.sender,
            "content": msg.content,
            "provider": msg.provider,
            "tools_used": tools_used or [],
            "attachments": attachments or [],
            "created_at": msg.created_at,
        }


def list_chat_sessions(user_id: int | None = None, limit: int = 30) -> list[dict[str, Any]]:
    with get_session() as session:
        stmt = (
            select(ChatSession)
            .order_by(ChatSession.is_pinned.desc(), ChatSession.updated_at.desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.where(ChatSession.user_id == user_id)
        sessions = session.scalars(stmt).all()
        result: list[dict[str, Any]] = []
        for s in sessions:
            msg_count = session.scalar(
                select(func.count(ChatMessage.id)).where(ChatMessage.thread_id == s.thread_id)
            ) or 0
            result.append(
                {
                    "thread_id": s.thread_id,
                    "user_id": s.user_id,
                    "role": s.role,
                    "title": s.title,
                    "is_pinned": bool(s.is_pinned),
                    "message_count": msg_count,
                    "created_at": s.created_at,
                    "updated_at": s.updated_at,
                }
            )
    return result


def set_chat_session_pinned(thread_id: str, is_pinned: bool | None = None) -> dict[str, Any] | None:
    """Ghim hoặc bỏ ghim một phiên hội thoại trong SQL."""
    with get_session() as session:
        sess = session.get(ChatSession, thread_id)
        if sess is None:
            return None
        sess.is_pinned = (not bool(sess.is_pinned)) if is_pinned is None else bool(is_pinned)
        session.flush()
        return {
            "thread_id": sess.thread_id,
            "is_pinned": bool(sess.is_pinned),
            "title": sess.title,
        }


def get_chat_messages(thread_id: str, limit: int = 100) -> list[dict[str, Any]]:
    with get_session() as session:
        rows = session.scalars(
            select(ChatMessage)
            .where(ChatMessage.thread_id == thread_id)
            .order_by(ChatMessage.id.asc())
            .limit(limit)
        ).all()
    return [
        {
            "id": m.id,
            "thread_id": m.thread_id,
            "sender": m.sender,
            "content": m.content,
            "provider": m.provider,
            "tools_used": json.loads(m.tools_used_json or "[]"),
            "attachments": json.loads(m.attachments_json or "[]"),
            "created_at": m.created_at,
        }
        for m in rows
    ]


def delete_chat_session(thread_id: str) -> bool:
    with get_session() as session:
        sess = session.get(ChatSession, thread_id)
        if sess is None:
            return False
        session.delete(sess)
        return True


# === RAG DOCUMENTS METADATA CRUD ===
def upsert_rag_document(
    filename: str,
    file_path: str,
    file_type: str,
    chunk_count: int,
    size_kb: float = 0.0,
    source_type: str = "local_file",
    uploaded_by: str = "Hệ thống",
    used_ocr: bool = False,
) -> dict[str, Any]:
    now = _now_iso()
    with get_session() as session:
        doc = session.scalar(select(RagDocument).where(RagDocument.filename == filename))
        if doc is None:
            doc = RagDocument(
                filename=filename,
                file_path=file_path,
                file_type=file_type,
                source_type=source_type,
                uploaded_by=uploaded_by,
                size_kb=round(size_kb, 1),
                chunk_count=chunk_count,
                used_ocr=used_ocr,
                updated_at=now,
            )
            session.add(doc)
        else:
            doc.file_path = file_path or doc.file_path
            doc.file_type = file_type or doc.file_type
            doc.source_type = source_type or doc.source_type
            doc.uploaded_by = uploaded_by or doc.uploaded_by
            doc.size_kb = round(size_kb, 1) if size_kb else doc.size_kb
            doc.chunk_count = chunk_count
            doc.used_ocr = used_ocr
            doc.updated_at = now
        session.flush()
        return _rag_doc_to_dict(doc)


def list_rag_documents() -> list[dict[str, Any]]:
    with get_session() as session:
        rows = session.scalars(select(RagDocument).order_by(RagDocument.updated_at.desc(), RagDocument.id.desc())).all()
    return [_rag_doc_to_dict(r) for r in rows]


def get_rag_document_by_id(doc_id: int) -> dict[str, Any] | None:
    with get_session() as session:
        row = session.get(RagDocument, doc_id)
    return _rag_doc_to_dict(row) if row else None


def delete_rag_document(doc_id: int) -> dict[str, Any] | None:
    with get_session() as session:
        row = session.get(RagDocument, doc_id)
        if row is None:
            return None
        info = _rag_doc_to_dict(row)
        session.delete(row)
        return info


def sync_existing_rag_docs_from_disk(chroma_files: dict[str, int]) -> int:
    """Đồng bộ siêu dữ liệu các file đang có trong ChromaDB vào bảng SQL rag_documents nếu chưa có."""
    data_dir = settings.resolved_data_raw_dir
    synced = 0
    for filename, chunk_count in chroma_files.items():
        found_path: Path | None = None
        if data_dir.exists():
            for p in data_dir.rglob("*"):
                if p.is_file() and p.name == filename:
                    found_path = p.resolve()
                    break

        rel_str = str(found_path) if found_path else ""
        size_kb = (found_path.stat().st_size / 1024) if found_path else 0.0
        ext = Path(filename).suffix.lstrip(".").lower()
        source_type = "local_file"
        if "web_notices" in rel_str:
            source_type = "web_crawl"
        elif "web_attachments" in rel_str:
            source_type = "web_attachment"
        elif "uploaded" in rel_str:
            source_type = "upload"

        with get_session() as session:
            exists = session.scalar(select(RagDocument).where(RagDocument.filename == filename))
        if exists is None:
            upsert_rag_document(
                filename=filename,
                file_path=rel_str,
                file_type=ext,
                chunk_count=chunk_count,
                size_kb=size_kb,
                source_type=source_type,
                uploaded_by="Hệ thống (Tuần 1)",
                used_ocr=(source_type == "web_attachment" and ext == "pdf"),
            )
            synced += 1
    return synced


# === EMAIL LOGS & SYNC STATE CRUD ===
def log_email(
    direction: str,
    recipient: str,
    subject: str,
    body: str,
    status: str,
) -> dict[str, Any]:
    now = _now_iso()
    with get_session() as session:
        item = EmailLog(
            direction=direction,
            recipient=recipient,
            subject=subject,
            body=body,
            status=status,
            created_at=now,
        )
        session.add(item)
        session.flush()
        return {
            "id": item.id,
            "direction": item.direction,
            "recipient": item.recipient,
            "subject": item.subject,
            "body": item.body,
            "status": item.status,
            "created_at": item.created_at,
        }


def list_email_logs(limit: int = 20) -> list[dict[str, Any]]:
    with get_session() as session:
        rows = session.scalars(select(EmailLog).order_by(EmailLog.id.desc()).limit(limit)).all()
    return [
        {
            "id": r.id,
            "direction": r.direction,
            "recipient": r.recipient,
            "subject": r.subject,
            "body": r.body,
            "status": r.status,
            "created_at": r.created_at,
        }
        for r in rows
    ]


def set_sync_state(key: str, value: str) -> None:
    now = _now_iso()
    with get_session() as session:
        row = session.get(SyncState, key)
        if row is None:
            session.add(SyncState(key=key, value=value, updated_at=now))
        else:
            row.value = value
            row.updated_at = now


def get_sync_state(key: str) -> dict[str, str] | None:
    with get_session() as session:
        row = session.get(SyncState, key)
    if row is None:
        return None
    return {"key": row.key, "value": row.value, "updated_at": row.updated_at}
