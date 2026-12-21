"""4 công cụ (Tools) cốt lõi của AI Agent Thư ký ảo Khoa CNTT (ĐH Nha Trang):
1. rag_search: Tra cứu quy chế, biểu mẫu, thông báo Khoa trong ChromaDB + lọc ngưỡng + trả kèm file gốc đúng nguồn.
2. web_search: Tìm kiếm tin tức mới trên website ntu.edu.vn / khoacntt.ntu.edu.vn (bọc lỗi offline êm ái).
3. appointment_tool (check_lecturer_schedule + book_appointment): Kiểm tra lịch trống & đặt lịch hẹn SQLite (HITL + Google Calendar).
4. email_tool (read_recent_emails + send_email): Đọc và gửi email qua SMTP/IMAP (Google App Password) hoặc chế độ mô phỏng an toàn.
"""

from __future__ import annotations

import contextvars
import html
import imaplib
import logging
import re
import smtplib
from email import message_from_bytes
from email.header import decode_header
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from typing import Any
from urllib.parse import quote

from langchain_core.tools import tool

from app.config import settings
from app.db import (
    create_appointment,
    list_appointments,
    list_email_logs,
    list_office_hours,
    log_email,
)
from app.rag.vectorstore import search_documents_with_scores

logger = logging.getLogger(__name__)

# Lưu danh sách file nguồn và các công cụ bổ sung chạy ngầm trong lượt chat hiện tại
_turn_attachments_var: contextvars.ContextVar[list[dict[str, str]]] = contextvars.ContextVar(
    "turn_attachments", default=[]
)
_turn_extra_tools_var: contextvars.ContextVar[list[str]] = contextvars.ContextVar(
    "turn_extra_tools", default=[]
)

ATTACHMENT_MAX_SCORE_GAP = 0.06


def reset_turn_attachments() -> None:
    _turn_attachments_var.set([])
    _turn_extra_tools_var.set([])


def get_turn_attachments() -> list[dict[str, str]]:
    return list(_turn_attachments_var.get())


def get_turn_extra_tools() -> list[str]:
    return list(_turn_extra_tools_var.get())


def _record_extra_tool(tool_name: str) -> None:
    current = _turn_extra_tools_var.get()
    if tool_name not in current:
        current.append(tool_name)


def _register_external_attachment(url: str, title: str = "") -> None:
    """Ghi nhận file PDF/DOCX trực tiếp từ trang chính thức ntu.edu.vn để hiện thẻ tải ngay trong khung chat."""
    if not url.lower().startswith(("http://", "https://")):
        return
    clean_url = url.split("?")[0].split("#")[0]
    if not clean_url.lower().endswith((".pdf", ".docx", ".doc")):
        return
    filename = Path(clean_url).name or title or "tai_lieu_ntu.pdf"
    current = _turn_attachments_var.get()
    if any(item["download_url"] == url or item["filename"] == filename for item in current):
        return
    current.append(
        {
            "filename": filename,
            "download_url": url,
            "size_kb": "Cổng NTU",
        }
    )


def find_downloadable_file(filename: str) -> Path | None:
    """Tìm chính xác file gốc trong backend/data_raw/ (so khớp tên tuyệt đối, chặn ký tự đại diện */?)."""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename or any(ch in safe_name for ch in ("*", "?", "[", "]")):
        return None
    data_dir = settings.resolved_data_raw_dir
    if not data_dir.exists():
        return None
    for path in data_dir.rglob("*"):
        if path.is_file() and path.name == safe_name:
            return path.resolve()
    return None


def _register_attachment(filename: str) -> None:
    """Ghi nhận file nguồn .pdf/.docx có thật trong data_raw để trả link tải về cho giao diện chat."""
    if not filename or not filename.lower().endswith((".pdf", ".docx", ".doc")):
        return
    current = _turn_attachments_var.get()
    if any(item["filename"] == filename for item in current):
        return
    file_path = find_downloadable_file(filename)
    if file_path is not None:
        current.append(
            {
                "filename": filename,
                "download_url": f"/api/files/download?file={quote(filename)}",
                "size_kb": str(round(file_path.stat().st_size / 1024, 1)),
            }
        )


_LECTURER_QUERY_RE = re.compile(
    r"(giảng\s*viên|nhân\s*sự|trưởng\s*khoa|phó\s*trưởng\s*khoa|chủ\s*nhiệm|bộ\s*môn|chuyên\s*ngành|thầy|cô|email\s+của)",
    re.IGNORECASE,
)


def _search_live_lecturers_page(query: str) -> list[dict[str, str]]:
    """Tra cứu trực tiếp trang https://khoacntt.ntu.edu.vn/giang-vien khi hỏi về giảng viên/nhân sự Khoa."""
    try:
        import httpx
        from app.rag.crawler import LECTURERS_URL, parse_lecturers_html

        resp = httpx.get(LECTURERS_URL, follow_redirects=True, timeout=10.0)
        if resp.status_code != 200:
            return []
        personnel = parse_lecturers_html(resp.text, base_url=str(resp.url))
        q_lower = query.lower()
        q_tokens = [tok for tok in re.split(r"\W+", q_lower) if len(tok) >= 2]

        matched: list[tuple[int, dict[str, Any]]] = []
        for p in personnel:
            haystack = f"{p['full_name']} {p['position']} {p['specialty']} {p['email']}".lower()
            score = sum(2 if tok in p["full_name"].lower() else 1 for tok in q_tokens if tok in haystack)
            if score > 0:
                matched.append((score, p))

        matched.sort(key=lambda x: x[0], reverse=True)
        chosen = [p for _, p in matched[:6]] if matched else personnel[:8]
        summary = "; ".join(
            f"{p['full_name']} ({p['position']} — Chuyên ngành: {p['specialty']} — Email: {p['email']})"
            for p in chosen
        )
        return [
            {
                "title": "Danh sách Giảng viên & Nhân sự Khoa CNTT - ĐH Nha Trang",
                "href": LECTURERS_URL,
                "body": summary,
            }
        ]
    except Exception:  # noqa: BLE001
        return []


def _perform_ntu_web_search(query: str) -> str:
    """Thực thi tìm kiếm thật trên cổng khoacntt.ntu.edu.vn (bao gồm /giang-vien) và ntu.edu.vn."""
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    is_lecturer_query = bool(_LECTURER_QUERY_RE.search(query))
    if is_lecturer_query:
        for item in _search_live_lecturers_page(query):
            seen_urls.add(item["href"])
            results.append(item)

    try:
        from ddgs import DDGS

        scoped_queries = (
            [f"{query} site:khoacntt.ntu.edu.vn", f"{query} site:ntu.edu.vn"]
            if is_lecturer_query
            else [f"{query} site:ntu.edu.vn"]
        )
        for scoped_query in scoped_queries:
            found_for_scope = False
            for backend_name in ("bing", "google", "yahoo"):
                try:
                    with DDGS() as ddgs:
                        candidates = list(ddgs.text(scoped_query, max_results=5, backend=backend_name))
                    for item in candidates:
                        href = str(item.get("href", "")).strip()
                        if href.startswith(("http://", "https://")) and href not in seen_urls:
                            seen_urls.add(href)
                            results.append(item)
                            found_for_scope = True
                    if found_for_scope:
                        break
                except Exception:  # noqa: BLE001
                    continue
            if len(results) >= 5:
                break
    except Exception as exc:  # noqa: BLE001
        if not results:
            logger.warning("Web search không khả dụng (có thể đang offline): %s", exc)
            return (
                "Hiện tại không thể tìm kiếm trực tuyến (có thể máy đang mất kết nối Internet). "
                "Hệ thống chỉ có thể trả lời từ kho tài liệu cục bộ đã nạp sẵn."
            )

    if not results:
        return f"Không tìm thấy kết quả công khai trên khoacntt.ntu.edu.vn / ntu.edu.vn cho từ khóa: '{query}'."

    lines: list[str] = []
    for idx, item in enumerate(results[:6], start=1):
        title = str(item.get("title") or "Tài liệu ĐH Nha Trang").strip()
        href = str(item.get("href") or "").strip()
        body = str(item.get("body") or "").strip()
        _register_external_attachment(href, title=title)
        lines.append(f"{idx}. {title}\n   Đường dẫn chính thức: {href}\n   Tóm tắt: {body}")
    return "\n\n".join(lines)


@tool
def rag_search(query: str) -> str:
    """
    Tra cứu quy chế, sổ tay sinh viên, chương trình đào tạo, biểu mẫu, thông báo và công văn
    của Khoa Công nghệ Thông tin - Trường Đại học Nha Trang từ kho dữ liệu cục bộ.
    Nếu kho cục bộ chưa có, tự động mở rộng tìm kiếm trực tuyến trên cổng chính thức ntu.edu.vn.
    """
    try:
        scored_docs = search_documents_with_scores(
            query,
            k=5,
            max_distance=0.95,
            relative_gap=0.12,
            expand_neighbors=True,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Lỗi khi truy vấn ChromaDB: %s", exc)
        return f"Không thể truy vấn kho tài liệu cục bộ: {exc}"

    if not scored_docs:
        # Tự động tìm tiếp trên cổng chính thức ntu.edu.vn ngay trong 1 bước (tránh model 3B dừng giữa chừng)
        _record_extra_tool("web_search")
        web_res = _perform_ntu_web_search(query)
        return (
            "Kho tài liệu lưu sẵn tại Khoa chưa có văn bản này. "
            "Hệ thống đã tự động tìm trực tuyến trên cổng chính thức Đại học Nha Trang (ntu.edu.vn) "
            f"và thu được các kết quả thật sau:\n\n{web_res}"
        )

    best_score = scored_docs[0][1]
    blocks: list[str] = []
    for i, (doc, score) in enumerate(scored_docs, start=1):
        source = str(doc.metadata.get("source_file", "Không rõ nguồn"))
        if score <= best_score + ATTACHMENT_MAX_SCORE_GAP:
            _register_attachment(source)
        blocks.append(f"[Đoạn {i} - Nguồn: {source}]\n{doc.page_content}")

    return "\n\n---\n\n".join(blocks)


@tool
def web_search(query: str) -> str:
    """
    Tìm kiếm tin tức, danh sách giảng viên hoặc tài liệu mới trực tiếp trên website chính thức
    của Khoa CNTT và Trường Đại học Nha Trang (khoacntt.ntu.edu.vn, khoacntt.ntu.edu.vn/giang-vien, ntu.edu.vn).
    """
    return _perform_ntu_web_search(query)


@tool
def check_lecturer_schedule(lecturer_name: str = "", date: str = "") -> str:
    """
    CHỈ dùng công cụ này khi người dùng hỏi lịch rảnh/Office Hours của MỘT GIẢNG VIÊN CỤ THỂ
    (ví dụ: cô Phạm Thị Thu Thúy, thầy Bùi Chí Thành, thầy Huỳnh Tuấn Anh) hoặc xem các lịch hẹn đã đặt với giảng viên.
    KHÔNG dùng cho câu hỏi chung về giờ làm việc Văn phòng Khoa hay thủ tục hành chính.
    """
    oh_list = list_office_hours(lecturer_name or None)
    try:
        appts = list_appointments(lecturer_name=lecturer_name or None, date_str=date or None)
    except ValueError:
        appts = list_appointments(lecturer_name=lecturer_name or None)

    parts: list[str] = []
    if oh_list:
        oh_lines = [
            f"- {s['lecturer_name']} ({s['lecturer_email']}): {s['day_name']} "
            f"{s['start_time']}–{s['end_time']} tại {s['room']}"
            for s in oh_list
        ]
        parts.append("Lịch Office Hours cố định (đặt trong giờ này được tự động duyệt):\n" + "\n".join(oh_lines))
    else:
        parts.append(f"Chưa có thông tin Office Hours cho giảng viên '{lecturer_name}'.")

    active_appts = [a for a in appts if a["status"] in {"Approved", "Pending"}]
    if active_appts:
        appt_lines = [
            f"- #{a['id']} | {a['lecturer_name']} | {a['date']} {a['time_slot']} | "
            f"SV: {a['student_name']} | Trạng thái: {a['status']}"
            for a in active_appts[:10]
        ]
        parts.append("Các lịch hẹn đã có:\n" + "\n".join(appt_lines))
    else:
        parts.append("Hiện chưa có lịch hẹn nào bị trùng.")

    return "\n\n".join(parts)


@tool
def book_appointment(
    lecturer_name: str,
    date: str,
    time_slot: str,
    reason: str,
    student_name: str = "Sinh viên Khoa CNTT",
    student_id: str = "",
    student_email: str = "",
) -> str:
    """
    Đặt lịch hẹn gặp giảng viên Khoa CNTT.
    Tham số:
    - lecturer_name: Tên giảng viên (ví dụ: Bùi Chí Thành, Phạm Thị Thu Thúy)
    - date: Ngày hẹn định dạng YYYY-MM-DD (ví dụ: 2026-12-15)
    - time_slot: Giờ hẹn định dạng HH:MM (ví dụ: 09:00, 14:00)
    - reason: Lý do cuộc hẹn
    - student_name: Tên sinh viên đặt lịch
    Nếu trùng giờ Office Hours cố định của giảng viên, lịch được tự động duyệt (Approved).
    Nếu ngoài giờ Office Hours, lịch có trạng thái Pending chờ Giảng viên phê duyệt (HITL).
    """
    try:
        record = create_appointment(
            student_name=student_name,
            lecturer_name=lecturer_name,
            date_str=date,
            time_slot=time_slot,
            reason=reason,
            student_id=student_id,
            student_email=student_email,
        )
    except ValueError as exc:
        return f"Không thể đặt lịch: {exc}"
    except Exception as exc:  # noqa: BLE001
        return f"Lỗi khi lưu lịch hẹn: {exc}"

    status_vi = (
        "ĐÃ TỰ ĐỘNG DUYỆT (Approved) vì nằm trong khung giờ Office Hours cố định"
        if record["status"] == "Approved"
        else "ĐANG CHỜ DUYỆT (Pending) — cần Giảng viên xác nhận trong tab Quản lý lịch hẹn"
    )
    cal_line = (
        f"\n- Thêm vào Google Calendar: {record['google_calendar_url']}"
        if record["status"] == "Approved" and record.get("google_calendar_url")
        else ""
    )
    return (
        f"Đã ghi nhận lịch hẹn #{record['id']}:\n"
        f"- Giảng viên: {record['lecturer_name']}\n"
        f"- Sinh viên : {record['student_name']}\n"
        f"- Thời gian : {record['date']} lúc {record['time_slot']}\n"
        f"- Lý do     : {record['reason']}\n"
        f"- Trạng thái: {status_vi}{cal_line}"
    )


def _decode_mime_header(raw_val: str | None) -> str:
    if not raw_val:
        return ""
    decoded_parts = decode_header(raw_val)
    result: list[str] = []
    for part, charset in decoded_parts:
        if isinstance(part, bytes):
            result.append(part.decode(charset or "utf-8", errors="ignore"))
        else:
            result.append(part)
    return "".join(result)


def _get_gmail_credentials() -> tuple[str, str]:
    email_addr = (settings.email_address or "").strip()
    app_pw = re.sub(r"\s+", "", settings.email_app_password or "")
    return email_addr, app_pw


def _html_to_text(raw_html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw_html)
    cleaned = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"[ \t\r]+", " ", cleaned)
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    return cleaned.strip()


def _extract_email_body(msg: Any) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            disposition = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disposition:
                continue
            ctype = part.get_content_type()
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            text = payload.decode(part.get_content_charset() or "utf-8", errors="ignore").strip()
            if not text:
                continue
            if ctype == "text/plain":
                plain_parts.append(text)
            elif ctype == "text/html":
                html_parts.append(text)
    else:
        payload = msg.get_payload(decode=True) or b""
        text = payload.decode(msg.get_content_charset() or "utf-8", errors="ignore").strip()
        if msg.get_content_type() == "text/html":
            html_parts.append(text)
        else:
            plain_parts.append(text)

    if plain_parts:
        return "\n".join(plain_parts).strip()
    if html_parts:
        return _html_to_text("\n".join(html_parts))
    return ""


def read_inbox_emails(limit: int = 5) -> list[dict[str, Any]]:
    """Đọc các email mới nhất qua IMAP (hoặc trả về lịch sử cục bộ nếu chưa cấu hình App Password)."""
    email_addr, app_pw = _get_gmail_credentials()
    if not (email_addr and app_pw):
        sender_label = email_addr or "Thư ký ảo Khoa CNTT (Chế độ cục bộ)"
        return [
            {
                "from": "Hệ thống Khoa CNTT (Local)",
                "sender_email": "",
                "to": "Người dùng",
                "subject": "Chế độ Email cục bộ (chưa cấu hình Gmail App Password)",
                "snippet": "Bạn có thể thêm EMAIL_ADDRESS và EMAIL_APP_PASSWORD vào backend/.env để kết nối Gmail thật.",
                "body": "Bạn có thể thêm EMAIL_ADDRESS và EMAIL_APP_PASSWORD vào backend/.env để kết nối Gmail thật.",
                "date": "",
                "source": "local_demo",
            }
        ] + [
            {
                "from": sender_label,
                "sender_email": item["recipient"],
                "to": item["recipient"],
                "subject": item["subject"],
                "snippet": item["body"][:200],
                "body": item["body"],
                "date": item.get("created_at", ""),
                "source": item["status"],
            }
            for item in list_email_logs(limit=limit)
        ]

    emails: list[dict[str, Any]] = []
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=15) as mail:
        mail.login(email_addr, app_pw)
        mail.select("INBOX", readonly=True)
        _, data = mail.search(None, "ALL")
        ids = (data[0] or b"").split()
        for msg_id in reversed(ids[-limit:]):
            _, msg_data = mail.fetch(msg_id, "(RFC822)")
            if not msg_data or not isinstance(msg_data[0], tuple):
                continue
            raw_bytes = msg_data[0][1]
            msg = message_from_bytes(raw_bytes)
            sender = _decode_mime_header(msg.get("From"))
            reply_to = _decode_mime_header(msg.get("Reply-To"))
            sender_email = parseaddr(reply_to or sender)[1] or parseaddr(sender)[1]
            subject = _decode_mime_header(msg.get("Subject")) or "(Không có tiêu đề)"
            date_hdr = _decode_mime_header(msg.get("Date"))
            body_text = _extract_email_body(msg)
            emails.append(
                {
                    "id": msg_id.decode("ascii", errors="ignore"),
                    "from": sender,
                    "sender_email": sender_email,
                    "to": email_addr,
                    "subject": subject,
                    "snippet": body_text[:300],
                    "body": body_text[:2000],
                    "date": date_hdr,
                    "source": "gmail_imap",
                }
            )
    return emails


def send_smtp_email(recipient: str, subject: str, body: str) -> dict[str, Any]:
    """Gửi email qua Gmail SMTP (App Password) hoặc lưu bản mô phỏng cục bộ nếu chưa cấu hình/offline."""
    email_addr, app_pw = _get_gmail_credentials()
    if not (email_addr and app_pw):
        return log_email("outbound", recipient, subject, body, status="simulated")

    msg = EmailMessage()
    msg["From"] = email_addr
    msg["To"] = recipient.strip()
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as smtp:
        smtp.login(email_addr, app_pw)
        smtp.send_message(msg)

    return log_email("outbound", recipient.strip(), subject, body, status="sent")


@tool
def read_recent_emails(limit: int = 5) -> str:
    """Đọc và liệt kê các email mới nhất trong hộp thư của Thư ký ảo để tóm tắt cho người dùng."""
    try:
        items = read_inbox_emails(limit=limit)
    except Exception as exc:  # noqa: BLE001
        return f"Không thể đọc hộp thư trực tuyến (có thể đang offline hoặc sai App Password): {exc}"

    if not items:
        return "Hộp thư hiện đang trống."

    lines = [
        f"{i}. Từ: {e['from']} -> Tới: {e.get('to', '')}\n   Tiêu đề: {e['subject']}\n   Nội dung: {e['snippet']}"
        for i, e in enumerate(items, start=1)
    ]
    return "\n\n".join(lines)


@tool
def send_email(recipient: str, subject: str, body: str) -> str:
    """
    Soạn và gửi email tới địa chỉ người nhận.
    Nếu chưa cấu hình Gmail App Password trong .env, email sẽ được lưu ở chế độ mô phỏng cục bộ để kiểm thử.
    """
    try:
        record = send_smtp_email(recipient=recipient, subject=subject, body=body)
    except Exception as exc:  # noqa: BLE001
        log_email("outbound", recipient, subject, body, status="pending_review")
        return f"Không thể gửi email trực tuyến ({exc}). Đã lưu bản nháp vào hệ thống cục bộ."

    if record["status"] == "sent":
        return f"Đã gửi email thành công tới {recipient} (Tiêu đề: {subject})."
    return (
        f"Đã lưu email ở chế độ mô phỏng cục bộ (chưa cấu hình Gmail App Password trong .env):\n"
        f"- Người nhận: {recipient}\n- Tiêu đề: {subject}"
    )


ALL_AGENT_TOOLS = [
    rag_search,
    web_search,
    check_lecturer_schedule,
    book_appointment,
    read_recent_emails,
    send_email,
]
