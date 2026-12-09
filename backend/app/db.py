"""Tầng quản lý cơ sở dữ liệu SQL linh hoạt bằng SQLAlchemy 2.0:
- Mặc định dùng SQLite cục bộ (DATABASE_URL=sqlite:///./app_data.db)
- Đổi 1 dòng DATABASE_URL trong .env để chạy PostgreSQL / MySQL / SQL Server.
Quản lý: Users, Office Hours, Appointments (HITL + Google Calendar), Chat History bền vững,
RAG Documents, Email Logs và Sync State.
"""

from __future__ import annotations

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
    RagDocument,
    SyncState,
    User,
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
        "location": "Khoa Công nghệ Thông tin - Trường Đại học Nha Trang",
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
        "LOCATION:Khoa Cong nghe Thong tin - Dai hoc Nha Trang\r\n"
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
    item = {
        "id": a.id,
        "student_user_id": a.student_user_id,
        "lecturer_user_id": a.lecturer_user_id,
        "student_name": a.student_name,
        "student_id": a.student_id,
        "student_email": a.student_email,
        "lecturer_name": a.lecturer_name,
        "date": a.date,
        "time_slot": a.time_slot,
        "reason": a.reason,
        "status": a.status,
        "is_office_hours": a.is_office_hours,
        "lecturer_note": a.lecturer_note,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }
    item["google_calendar_url"] = build_google_calendar_url(item)
    item["ics_url"] = f"/api/appointments/{item['id']}/ics"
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
    """Tự động bổ sung các cột khóa ngoại mới nếu nâng cấp từ file app_data.db Tuần 2 cũ."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    migrations: list[tuple[str, str, str]] = [
        ("office_hours", "lecturer_id", "INTEGER"),
        ("appointments", "student_user_id", "INTEGER"),
        ("appointments", "lecturer_user_id", "INTEGER"),
    ]
    with engine.begin() as conn:
        for table_name, col_name, col_type in migrations:
            if table_name in existing_tables:
                cols = {c["name"] for c in inspector.get_columns(table_name)}
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))


def init_db() -> None:
    """Khởi tạo toàn bộ bảng SQLAlchemy, nâng cấp cột cũ nếu có và nạp dữ liệu mẫu chuẩn."""
    engine = get_engine()
    _ensure_compatible_columns(engine)
    Base.metadata.create_all(bind=engine)

    now = _now_iso()
    with get_session() as session:
        # 1. Seed bảng users (Sinh viên & Giảng viên Khoa CNTT mẫu)
        user_count = session.scalar(select(func.count(User.id))) or 0
        if user_count == 0:
            seed_users = [
                User(
                    username="sv_k65",
                    full_name="Nguyễn Lê Phi Hào",
                    email="hao.nlp.65cntt@ntu.edu.vn",
                    role="student",
                    student_id="65130812",
                    department="Khoa Công nghệ Thông tin (K65)",
                    created_at=now,
                ),
                User(
                    username="gv_hungnd",
                    full_name="Nguyễn Đình Hưng",
                    email="hungnd@ntu.edu.vn",
                    role="lecturer",
                    student_id="",
                    department="Khoa Công nghệ Thông tin",
                    created_at=now,
                ),
                User(
                    username="gv_khoatv",
                    full_name="Trần Văn Khoa",
                    email="khoatv@ntu.edu.vn",
                    role="lecturer",
                    student_id="",
                    department="Bộ môn Hệ thống thông tin",
                    created_at=now,
                ),
                User(
                    username="gv_tamltm",
                    full_name="Lê Thị Minh Tâm",
                    email="tamltm@ntu.edu.vn",
                    role="lecturer",
                    student_id="",
                    department="Bộ môn Khoa học máy tính",
                    created_at=now,
                ),
            ]
            session.add_all(seed_users)
            session.flush()

        # Tra map email -> user.id cho giảng viên
        lecturers = {
            u.email.lower(): u.id
            for u in session.scalars(select(User).where(User.role == "lecturer")).all()
        }

        # 2. Seed bảng office_hours nếu trống, hoặc liên kết lecturer_id nếu đang null
        oh_count = session.scalar(select(func.count(OfficeHour.id))) or 0
        if oh_count == 0:
            seed_slots = [
                ("Nguyễn Đình Hưng", "hungnd@ntu.edu.vn", 1, "08:00", "11:00", "Phòng B2.04 (VP Khoa CNTT)"),
                ("Nguyễn Đình Hưng", "hungnd@ntu.edu.vn", 3, "14:00", "16:30", "Phòng B2.04 (VP Khoa CNTT)"),
                ("Trần Văn Khoa", "khoatv@ntu.edu.vn", 2, "09:00", "11:30", "Phòng B2.05 (Bộ môn HTTT)"),
                ("Lê Thị Minh Tâm", "tamltm@ntu.edu.vn", 4, "13:30", "16:00", "Phòng B2.06 (Bộ môn KHMT)"),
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


# === USERS CRUD ===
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


def is_within_office_hours(lecturer_name: str, date_str: str, time_slot: str) -> tuple[bool, str, str, int | None]:
    """
    Kiểm tra ngày (YYYY-MM-DD) và giờ (HH:MM) có nằm trong khung Office Hours không.
    Returns: (is_inside, room, canonical_lecturer_name, lecturer_user_id)
    """
    norm_date = normalize_date_str(date_str)
    norm_time = normalize_time_slot(time_slot)
    dt = datetime.strptime(norm_date, "%Y-%m-%d")
    dow = dt.weekday()
    slots = list_office_hours(lecturer_name)
    canonical = slots[0]["lecturer_name"] if slots else normalize_lecturer_name(lecturer_name)
    lecturer_uid = slots[0]["lecturer_id"] if slots else None
    for slot in slots:
        if slot["day_of_week"] == dow and slot["start_time"] <= norm_time < slot["end_time"]:
            return True, str(slot["room"]), str(slot["lecturer_name"]), slot["lecturer_id"]
    return False, "", str(canonical), lecturer_uid


def list_appointments(
    lecturer_name: str | None = None,
    status: str | None = None,
    date_str: str | None = None,
) -> list[dict[str, Any]]:
    with get_session() as session:
        stmt = select(Appointment).order_by(Appointment.date.desc(), Appointment.time_slot.asc(), Appointment.id.desc())
        if lecturer_name:
            clean = normalize_lecturer_name(lecturer_name).lower()
            stmt = stmt.where(func.lower(Appointment.lecturer_name).like(f"%{clean}%"))
        if status:
            stmt = stmt.where(Appointment.status == status)
        if date_str:
            stmt = stmt.where(Appointment.date == normalize_date_str(date_str))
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
    norm_date = normalize_date_str(date_str)
    norm_time = normalize_time_slot(time_slot)
    inside_oh, room, canonical_lecturer, lecturer_uid = is_within_office_hours(lecturer_name, norm_date, norm_time)

    with get_session() as session:
        conflict = session.scalar(
            select(Appointment).where(
                func.lower(Appointment.lecturer_name).like(f"%{canonical_lecturer.lower()}%"),
                Appointment.date == norm_date,
                Appointment.time_slot == norm_time,
                Appointment.status.in_(["Approved", "Pending"]),
            )
        )
        if conflict is not None:
            raise ValueError(
                f"Khung giờ {norm_time} ngày {norm_date} của giảng viên {canonical_lecturer} "
                f"đã có lịch hẹn #{conflict.id} ({conflict.status})."
            )

        status = "Approved" if inside_oh else "Pending"
        note = f"Tự động duyệt theo lịch Office Hours ({room})." if inside_oh else ""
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
            lecturer_note=note,
            created_at=now,
            updated_at=now,
        )
        session.add(appt)
        session.flush()
        return _appt_to_dict(appt)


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
        stmt = select(ChatSession).order_by(ChatSession.updated_at.desc()).limit(limit)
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
                    "message_count": msg_count,
                    "created_at": s.created_at,
                    "updated_at": s.updated_at,
                }
            )
    return result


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
