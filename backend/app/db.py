"""Quản lý cơ sở dữ liệu SQLite cục bộ: Office Hours, Lịch hẹn (HITL), Nhật ký Email & Trạng thái đồng bộ."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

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
                day_of_week INTEGER NOT NULL, -- 0=Thứ 2 .. 6=Chủ nhật
                start_time TEXT NOT NULL,     -- HH:MM
                end_time TEXT NOT NULL,       -- HH:MM
                room TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_name TEXT NOT NULL,
                student_id TEXT DEFAULT '',
                student_email TEXT DEFAULT '',
                lecturer_name TEXT NOT NULL,
                date TEXT NOT NULL,           -- YYYY-MM-DD
                time_slot TEXT NOT NULL,      -- HH:MM
                reason TEXT NOT NULL,
                status TEXT NOT NULL,         -- Approved | Pending | Rejected
                is_office_hours INTEGER NOT NULL DEFAULT 0,
                lecturer_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                direction TEXT NOT NULL,      -- outbound | draft | inbound_cached
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL,         -- sent | simulated | pending_review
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
    with get_conn() as conn:
        if lecturer_name:
            rows = conn.execute(
                "SELECT * FROM office_hours WHERE LOWER(lecturer_name) LIKE LOWER(?) ORDER BY day_of_week, start_time",
                (f"%{lecturer_name.strip()}%",),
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


def is_within_office_hours(lecturer_name: str, date_str: str, time_slot: str) -> tuple[bool, str]:
    """
    Kiểm tra xem ngày (YYYY-MM-DD) và giờ (HH:MM) có nằm trong khung Office Hours của giảng viên không.
    Returns: (is_inside, room_or_message)
    """
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    dow = dt.weekday()  # 0=Mon .. 6=Sun
    slots = list_office_hours(lecturer_name)
    for slot in slots:
        if slot["day_of_week"] == dow and slot["start_time"] <= time_slot < slot["end_time"]:
            return True, str(slot["room"])
    return False, ""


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
        params.append(f"%{lecturer_name.strip()}%")
    if status:
        clauses.append("status = ?")
        params.append(status)
    if date_str:
        clauses.append("date = ?")
        params.append(date_str)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM appointments {where_sql} ORDER BY date DESC, time_slot ASC, id DESC",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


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
    - Kiểm tra trùng lịch đã đặt (Approved hoặc Pending) cùng giảng viên, ngày, giờ.
    - Nếu nằm trong Office Hours cố định -> tự động duyệt ('Approved').
    - Nếu ngoài Office Hours -> đặt trạng thái 'Pending' để Giảng viên duyệt (HITL).
    """
    with get_conn() as conn:
        conflict = conn.execute(
            """
            SELECT id, status FROM appointments
            WHERE LOWER(lecturer_name) LIKE LOWER(?)
              AND date = ? AND time_slot = ?
              AND status IN ('Approved', 'Pending')
            """,
            (f"%{lecturer_name.strip()}%", date_str, time_slot),
        ).fetchone()
        if conflict:
            raise ValueError(
                f"Khung giờ {time_slot} ngày {date_str} của giảng viên {lecturer_name} "
                f"đã có lịch hẹn #{conflict['id']} ({conflict['status']})."
            )

        inside_oh, room = is_within_office_hours(lecturer_name, date_str, time_slot)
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
                lecturer_name.strip(),
                date_str.strip(),
                time_slot.strip(),
                reason.strip(),
                status,
                1 if inside_oh else 0,
                note,
                now,
                now,
            ),
        )
        new_id = cur.lastrowid
        row = conn.execute("SELECT * FROM appointments WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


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
    return dict(row)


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
