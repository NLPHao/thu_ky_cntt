"""Quản lý cơ sở dữ liệu SQLite cục bộ: Office Hours, Lịch hẹn (HITL + Google Calendar), Nhật ký Email & Đồng bộ."""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator
from urllib.parse import urlencode

from app.config import settings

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
    """Tạo đường link 'Thêm vào Google Calendar' trực tiếp cho lịch hẹn (không cần OAuth2 phức tạp)."""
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


def _enrich_appointment(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["google_calendar_url"] = build_google_calendar_url(item)
    item["ics_url"] = f"/api/appointments/{item['id']}/ics"
    return item


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """Mở kết nối SQLite cục bộ với Row factory."""
    db_path = settings.resolved_sqlite_db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Khởi tạo các bảng SQLite và nạp dữ liệu mẫu Office Hours nếu chưa có."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS office_hours (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lecturer_name TEXT NOT NULL,
                lecturer_email TEXT NOT NULL,
                day_of_week INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                room TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_name TEXT NOT NULL,
                student_id TEXT DEFAULT '',
                student_email TEXT DEFAULT '',
                lecturer_name TEXT NOT NULL,
                date TEXT NOT NULL,
                time_slot TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL,
                is_office_hours INTEGER NOT NULL DEFAULT 0,
                lecturer_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                direction TEXT NOT NULL,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sync_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )

        count = conn.execute("SELECT COUNT(*) FROM office_hours").fetchone()[0]
        if count == 0:
            seed_slots = [
                ("Nguyễn Đình Hưng", "hungnd@ntu.edu.vn", 1, "08:00", "11:00", "Phòng B2.04 (VP Khoa CNTT)"),
                ("Nguyễn Đình Hưng", "hungnd@ntu.edu.vn", 3, "14:00", "16:30", "Phòng B2.04 (VP Khoa CNTT)"),
                ("Trần Văn Khoa", "khoatv@ntu.edu.vn", 2, "09:00", "11:30", "Phòng B2.05 (Bộ môn HTTT)"),
                ("Lê Thị Minh Tâm", "tamltm@ntu.edu.vn", 4, "13:30", "16:00", "Phòng B2.06 (Bộ môn KHMT)"),
            ]
            conn.executemany(
                """
                INSERT INTO office_hours (lecturer_name, lecturer_email, day_of_week, start_time, end_time, room)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                seed_slots,
            )


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def list_office_hours(lecturer_name: str | None = None) -> list[dict[str, Any]]:
    """Lấy danh sách khung giờ tiếp sinh viên cố định (Office Hours)."""
    clean_name = normalize_lecturer_name(lecturer_name) if lecturer_name else ""
    with get_conn() as conn:
        if clean_name:
            rows = conn.execute(
                "SELECT * FROM office_hours WHERE LOWER(lecturer_name) LIKE LOWER(?) ORDER BY day_of_week, start_time",
                (f"%{clean_name}%",),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM office_hours ORDER BY lecturer_name, day_of_week, start_time"
            ).fetchall()
    result: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["day_name"] = DAY_NAMES_VI.get(item["day_of_week"], "")
        result.append(item)
    return result


def is_within_office_hours(lecturer_name: str, date_str: str, time_slot: str) -> tuple[bool, str, str]:
    """
    Kiểm tra ngày (YYYY-MM-DD) và giờ (HH:MM) có nằm trong khung Office Hours không.
    Returns: (is_inside, room, matched_canonical_lecturer_name)
    """
    norm_date = normalize_date_str(date_str)
    norm_time = normalize_time_slot(time_slot)
    dt = datetime.strptime(norm_date, "%Y-%m-%d")
    dow = dt.weekday()
    slots = list_office_hours(lecturer_name)
    canonical = slots[0]["lecturer_name"] if slots else normalize_lecturer_name(lecturer_name)
    for slot in slots:
        if slot["day_of_week"] == dow and slot["start_time"] <= norm_time < slot["end_time"]:
            return True, str(slot["room"]), str(slot["lecturer_name"])
    return False, "", str(canonical)


def list_appointments(
    lecturer_name: str | None = None,
    status: str | None = None,
    date_str: str | None = None,
) -> list[dict[str, Any]]:
    """Liệt kê các lịch hẹn theo bộ lọc."""
    clauses: list[str] = []
    params: list[Any] = []
    if lecturer_name:
        clauses.append("LOWER(lecturer_name) LIKE LOWER(?)")
        params.append(f"%{normalize_lecturer_name(lecturer_name)}%")
    if status:
        clauses.append("status = ?")
        params.append(status)
    if date_str:
        clauses.append("date = ?")
        params.append(normalize_date_str(date_str))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM appointments {where_sql} ORDER BY date DESC, time_slot ASC, id DESC",
            params,
        ).fetchall()
    return [_enrich_appointment(r) for r in rows]


def get_appointment_by_id(appointment_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
    return _enrich_appointment(row) if row else None


def create_appointment(
    student_name: str,
    lecturer_name: str,
    date_str: str,
    time_slot: str,
    reason: str,
    student_id: str = "",
    student_email: str = "",
) -> dict[str, Any]:
    """
    Tạo lịch hẹn mới trong SQLite:
    - Chuẩn hóa ngày, giờ (HH:MM) và tên giảng viên (bỏ danh xưng).
    - Kiểm tra trùng lịch đã đặt (Approved hoặc Pending).
    - Nếu nằm trong Office Hours cố định -> tự động duyệt ('Approved').
    - Nếu ngoài Office Hours -> đặt trạng thái 'Pending' để Giảng viên duyệt (HITL).
    """
    norm_date = normalize_date_str(date_str)
    norm_time = normalize_time_slot(time_slot)
    inside_oh, room, canonical_lecturer = is_within_office_hours(lecturer_name, norm_date, norm_time)

    with get_conn() as conn:
        conflict = conn.execute(
            """
            SELECT id, status FROM appointments
            WHERE LOWER(lecturer_name) LIKE LOWER(?)
              AND date = ? AND time_slot = ?
              AND status IN ('Approved', 'Pending')
            """,
            (f"%{canonical_lecturer}%", norm_date, norm_time),
        ).fetchone()
        if conflict:
            raise ValueError(
                f"Khung giờ {norm_time} ngày {norm_date} của giảng viên {canonical_lecturer} "
                f"đã có lịch hẹn #{conflict['id']} ({conflict['status']})."
            )

        status = "Approved" if inside_oh else "Pending"
        note = f"Tự động duyệt theo lịch Office Hours ({room})." if inside_oh else ""
        now = _now_iso()

        cur = conn.execute(
            """
            INSERT INTO appointments (
                student_name, student_id, student_email, lecturer_name,
                date, time_slot, reason, status, is_office_hours, lecturer_note,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_name.strip(),
                student_id.strip(),
                student_email.strip(),
                canonical_lecturer,
                norm_date,
                norm_time,
                reason.strip(),
                status,
                1 if inside_oh else 0,
                note,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM appointments WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _enrich_appointment(row)


def review_appointment(
    appointment_id: int,
    decision: str,
    lecturer_note: str = "",
) -> dict[str, Any] | None:
    """Giảng viên duyệt ('Approved') hoặc từ chối ('Rejected') lịch hẹn Pending (HITL)."""
    if decision not in {"Approved", "Rejected"}:
        raise ValueError("Trạng thái duyệt phải là 'Approved' hoặc 'Rejected'.")

    now = _now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE appointments
            SET status = ?, lecturer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (decision, lecturer_note.strip(), now, appointment_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
    return _enrich_appointment(row)


def log_email(
    direction: str,
    recipient: str,
    subject: str,
    body: str,
    status: str,
) -> dict[str, Any]:
    """Lưu lịch sử gửi/soạn email vào SQLite."""
    now = _now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO email_logs (direction, recipient, subject, body, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (direction, recipient, subject, body, status, now),
        )
        row = conn.execute("SELECT * FROM email_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def list_email_logs(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM email_logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def set_sync_state(key: str, value: str) -> None:
    now = _now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO sync_state (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )


def get_sync_state(key: str) -> dict[str, str] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT key, value, updated_at FROM sync_state WHERE key = ?", (key,)).fetchone()
    return dict(row) if row else None
