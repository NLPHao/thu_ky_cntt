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
from datetime import datetime, timedelta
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
    format_suggested_slots,
    get_lecturer_teaching_schedule,
    is_meaningful_appointment_reason,
    is_within_office_hours,
    list_appointments,
    list_email_logs,
    list_office_hours,
    log_email,
    suggest_available_slots,
)
from app.llm import clean_model_output, get_ollama_llm
from app.rag.vectorstore import search_documents_with_scores

logger = logging.getLogger(__name__)

# Lưu danh sách file nguồn, công cụ bổ sung và thông tin người dùng đang đăng nhập trong lượt chat
_turn_attachments_var: contextvars.ContextVar[list[dict[str, str]]] = contextvars.ContextVar(
    "turn_attachments", default=[]
)
_turn_extra_tools_var: contextvars.ContextVar[list[str]] = contextvars.ContextVar(
    "turn_extra_tools", default=[]
)
_turn_user_var: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "turn_user", default=None
)

ATTACHMENT_MAX_SCORE_GAP = 0.06


def reset_turn_attachments(user_info: dict[str, Any] | None = None) -> None:
    _turn_attachments_var.set([])
    _turn_extra_tools_var.set([])
    _turn_user_var.set(user_info)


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


def _split_lecturer_names(raw_names: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\s*(?:,|;|\bvà\b|&|\+)\s*", raw_names or "", flags=re.IGNORECASE)]
    return [p for p in parts if len(p) >= 2]


_STATUS_DISPLAY_VI = {
    "Approved": "Đã phê duyệt (chính thức lên lịch)",
    "Pending": "Đang chờ giảng viên phê duyệt",
    "Rejected": "Đã từ chối",
}


def _format_single_appointment_line(a: dict[str, Any], viewer_role: str) -> str:
    day_prefix = f"{a['day_name']}, " if a.get("day_name") else ""
    st_vi = _STATUS_DISPLAY_VI.get(a["status"], a["status"])
    oh_list = list_office_hours(a["lecturer_name"])
    room_str = str(oh_list[0]["room"]) if oh_list else "Tầng 7 Nhà Đa năng (NDN)"
    who_part = (
        f"Giảng viên: {a['lecturer_name']}"
        if viewer_role == "student"
        else f"Sinh viên: {a['student_name']}"
        + (f" (MSSV: {a['student_id']})" if a.get("student_id") else "")
        + (f" | Giảng viên: {a['lecturer_name']}" if viewer_role == "admin" else "")
    )
    note_part = f"\n  Ghi chú giảng viên: {a['lecturer_note']}" if a.get("lecturer_note") else ""
    return (
        f"- Lịch hẹn #{a['id']} | {day_prefix}ngày {a['date']} lúc {a['time_slot']} tại {room_str}\n"
        f"  {who_part}\n"
        f"  Trạng thái: {st_vi}\n"
        f"  Nội dung: {a['reason']}{note_part}"
    )


@tool
def get_my_appointments(scope: str = "all") -> str:
    """
    Xem danh sách toàn bộ lịch hẹn hiện có của CHÍNH TÀI KHOẢN ĐANG ĐĂNG NHẬP (đã tự động sắp xếp tăng dần theo ngày và giờ).
    BẮT BUỘC gọi công cụ này ngay lập tức (KHÔNG hỏi tên giảng viên hay thông tin cá nhân) khi người dùng hỏi:
    - "Tuần này tôi có lịch hẹn nào không?"
    - "Hôm nay / sắp tới tôi có lịch hẹn gì không?"
    - "Liệt kê / xem toàn bộ lịch hẹn của tôi"
    Tham số scope (tùy chọn): "this_week", "today", hoặc "all" (mặc định lấy toàn bộ và tách rõ lịch trong tuần này & sắp tới).
    """
    active_user = _turn_user_var.get()
    if not active_user:
        return "Không xác định được tài khoản đang đăng nhập để tra cứu lịch hẹn cá nhân."

    role = active_user.get("role", "student")
    if role == "student":
        all_items = list_appointments(
            ascending=True,
            student_user_id=active_user.get("id"),
            student_email=active_user.get("email"),
            student_name=active_user.get("full_name"),
        )
        owner_label = f"sinh viên {active_user['full_name']}"
    elif role == "lecturer":
        all_items = list_appointments(
            lecturer_name=active_user.get("full_name"),
            ascending=True,
        )
        owner_label = f"giảng viên {active_user['full_name']}"
    else:
        all_items = list_appointments(ascending=True)
        owner_label = "toàn Khoa Công nghệ Thông tin"

    today = datetime.now().date()
    today_str = today.strftime("%Y-%m-%d")
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    week_start = monday.strftime("%Y-%m-%d")
    week_end = sunday.strftime("%Y-%m-%d")

    if not all_items:
        return (
            f"Hiện tại {owner_label} chưa có lịch hẹn nào trong hệ thống "
            f"(tuần này từ {week_start} đến {week_end} cũng trống hoàn toàn)."
        )

    this_week = [a for a in all_items if week_start <= a["date"] <= week_end]
    upcoming_later = [a for a in all_items if a["date"] > week_end]
    past_earlier = [a for a in all_items if a["date"] < week_start]

    blocks: list[str] = [
        f"Tổng hợp toàn bộ lịch hẹn của {owner_label} (tổng cộng {len(all_items)} lịch hẹn, đã sắp xếp theo thứ tự thời gian):"
    ]

    if scope == "today":
        today_items = [a for a in all_items if a["date"] == today_str]
        if today_items:
            blocks.append(
                f"1. Lịch hẹn NGAY HÔM NAY ({today_str}):\n"
                + "\n".join(_format_single_appointment_line(a, role) for a in today_items)
            )
        else:
            blocks.append(f"1. Hôm nay ({today_str}): Không có lịch hẹn nào.")

    if this_week:
        blocks.append(
            f"• Lịch hẹn TRONG TUẦN NÀY ({week_start} đến {week_end} — {len(this_week)} lịch):\n"
            + "\n".join(_format_single_appointment_line(a, role) for a in this_week)
        )
    else:
        blocks.append(
            f"• Trong tuần này ({week_start} đến {week_end}): Hiện chưa có lịch hẹn nào."
        )

    if upcoming_later:
        blocks.append(
            f"• Các lịch hẹn SẮP TỚI ở các tuần tiếp theo ({len(upcoming_later)} lịch):\n"
            + "\n".join(_format_single_appointment_line(a, role) for a in upcoming_later)
        )

    if past_earlier:
        blocks.append(
            f"• Các lịch hẹn các tuần trước ({len(past_earlier)} lịch):\n"
            + "\n".join(_format_single_appointment_line(a, role) for a in past_earlier[:5])
        )

    return "\n\n".join(blocks)


@tool
def check_lecturer_schedule(lecturer_name: str = "", date: str = "") -> str:
    """
    Tra cứu lịch tiếp sinh viên, lịch giảng dạy trên lớp (khung giờ giảng viên bận), các lịch hẹn đã đặt
    và ĐỀ XUẤT CÁC KHUNG GIỜ TRỐNG GẦN NHẤT (kể cả ngay trong ngày hôm nay nếu còn trống) của một hoặc nhiều giảng viên.
    Dùng công cụ này khi sinh viên hỏi giảng viên rảnh lúc nào, muốn gặp ngay trong ngày, hoặc cần tìm khung giờ trống.
    """
    names = _split_lecturer_names(lecturer_name) if lecturer_name.strip() else [""]
    sections: list[str] = [
        "Quy định giờ hành chính tiếp sinh viên Khoa CNTT: Thứ 2 – Thứ 6 (Sáng 07:30–11:30, Chiều 13:30–17:00; nghỉ trưa 11:30–13:30 và cuối tuần)."
    ]

    for single_name in names:
        oh_list = list_office_hours(single_name or None)
        teaching_list = get_lecturer_teaching_schedule(single_name) if single_name else []
        try:
            appts = list_appointments(lecturer_name=single_name or None, date_str=date or None)
        except ValueError:
            appts = list_appointments(lecturer_name=single_name or None)

        parts: list[str] = []
        if oh_list:
            oh_lines = [
                f"- {s['lecturer_name']} ({s['lecturer_email']}): {s['day_name']} "
                f"{s['start_time']}–{s['end_time']} tại {s['room']}"
                for s in oh_list[:12]
            ]
            parts.append("Khung giờ tiếp sinh viên gợi ý:\n" + "\n".join(oh_lines))
        elif single_name:
            parts.append(f"Không tìm thấy khung giờ tiếp sinh viên cho giảng viên '{single_name}'.")

        if teaching_list:
            teach_lines = [
                f"- {t['day_name']} ({t['start_time']}–{t['end_time']}): Đang giảng dạy học phần "
                f"'{t['course']}' tại {t['classroom']} (BẬN — không tiếp sinh viên)"
                for t in teaching_list
            ]
            parts.append("Lịch giảng dạy cố định trên lớp (khung giờ bận):\n" + "\n".join(teach_lines))

        active_appts = [a for a in appts if a["status"] in {"Approved", "Pending"}]
        if active_appts:
            appt_lines = [
                f"- #{a['id']} | {a['lecturer_name']} | {a['date']} {a['time_slot']} | "
                f"SV: {a['student_name']} | Trạng thái: {a['status']}"
                for a in active_appts[:8]
            ]
            parts.append("Các khung giờ đã có sinh viên đăng ký:\n" + "\n".join(appt_lines))
        else:
            parts.append("Hiện chưa có lịch hẹn nào bị trùng.")

        if single_name:
            suggested_txt = format_suggested_slots(single_name, prefer_date=date or None, limit=4)
            if suggested_txt:
                parts.append(suggested_txt)

        sections.append("\n\n".join(parts))

    return "\n\n====================\n\n".join(sections)


_POLITE_MARKERS = ("kính", "xin phép", "mong thầy", "mong cô", "trân trọng", "dạ thưa")


def _fallback_polite_reason(raw_reason: str) -> str:
    cleaned = " ".join(raw_reason.strip().split()).rstrip(".!;")
    if not cleaned:
        return "Em kính xin phép đặt lịch hẹn gặp Thầy/Cô để trao đổi về vấn đề học tập. Rất mong Thầy/Cô sắp xếp thời gian hỗ trợ em."
    lowered_first = cleaned[0].lower() + cleaned[1:] if len(cleaned) > 1 else cleaned.lower()
    if lowered_first.startswith(("em ", "xin ", "kính ")):
        return f"{cleaned[0].upper() + cleaned[1:]}. Rất mong nhận được sự sắp xếp và hướng dẫn của Thầy/Cô."
    return (
        f"Em kính xin phép đặt lịch hẹn gặp Thầy/Cô để {lowered_first}. "
        f"Rất mong Thầy/Cô xem xét và sắp xếp thời gian hướng dẫn giúp em."
    )


def polish_appointment_reason(
    raw_reason: str,
    lecturer_name: str = "",
    force: bool = False,
) -> str:
    """
    Dùng Local AI (qwen2.5:3b) viết lại lý do đặt lịch ngắn gọn của sinh viên
    (ví dụ: 'trao đổi về đề tài A') thành lời nhắn trang trọng, lễ phép và lịch sự gửi tới giảng viên.
    """
    cleaned = " ".join((raw_reason or "").strip().split())
    if not cleaned:
        return _fallback_polite_reason("")

    lower_txt = cleaned.lower()
    if not force and len(cleaned) >= 70 and any(m in lower_txt for m in _POLITE_MARKERS):
        return cleaned

    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        llm = get_ollama_llm(temperature=0.2)
        lec_hint = f" (gửi tới Giảng viên {lecturer_name})" if lecturer_name else ""
        resp = llm.invoke(
            [
                SystemMessage(
                    content=(
                        "Bạn là Thư ký ảo Khoa Công nghệ Thông tin - Trường Đại học Nha Trang. "
                        "Nhiệm vụ: viết lại lý do xin đặt lịch hẹn của sinh viên thành một lời nhắn thật lịch sự, "
                        "lễ phép, trang trọng và hợp lý để gửi tới giảng viên. "
                        "Quy tắc bắt buộc:\n"
                        "- Viết gọn trong 1 đến 2 câu hoàn chỉnh bằng tiếng Việt, xưng 'em', gọi 'Thầy/Cô'.\n"
                        "- Giữ nguyên 100% chủ đề/ý chính của sinh viên, TUYỆT ĐỐI không tự bịa thêm tên đề tài, ngày giờ hay thông tin không có trong câu gốc.\n"
                        "- CHỈ trả về đúng nội dung lời nhắn đã viết lại, không thêm lời dẫn, không đặt trong dấu ngoặc kép."
                    )
                ),
                HumanMessage(content=f"Nội dung gốc sinh viên nhập{lec_hint}: {cleaned}"),
            ]
        )
        rewritten = clean_model_output(str(resp.content or "")).strip().strip('"').strip("“”").strip()
        if len(rewritten) >= 20:
            return rewritten
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không gọi được LLM để chau chuốt lý do hẹn, dùng mẫu lịch sự: %s", exc)

    return _fallback_polite_reason(cleaned)


def notify_lecturer_new_appointment(appt: dict[str, Any]) -> dict[str, Any]:
    """
    Gửi email thông báo yêu cầu đặt lịch hẹn mới (trạng thái Chờ duyệt) đến giảng viên.
    Ở chế độ thử nghiệm mặc định (allow_external_faculty_emails=False), thư được chuyển tiếp an toàn
    về hộp thư hệ thống để kiểm thử thực tế mà không làm phiền email công vụ @ntu.edu.vn thật của giảng viên.
    """
    inside_oh, room, canonical_lec, _, lecturer_email = is_within_office_hours(
        appt["lecturer_name"], appt["date"], appt["time_slot"]
    )
    lecturer_email = appt.get("lecturer_email") or lecturer_email or ""
    room_display = appt.get("room") or room or "Tầng 7 Nhà Đa năng (NDN)"
    oh_label = (
        "Nằm trong khung giờ tiếp sinh viên gợi ý"
        if (appt.get("is_office_hours") or inside_oh)
        else "Ngoài khung giờ tiếp sinh viên cố định"
    )

    mssv_str = f" (MSSV: {appt['student_id']})" if appt.get("student_id") else ""
    sv_mail_str = f" — Email: {appt['student_email']}" if appt.get("student_email") else ""

    subject = (
        f"[Khoa CNTT - ĐH Nha Trang] Yêu cầu đặt lịch hẹn mới (#{appt['id']}) "
        f"từ sinh viên {appt['student_name']}"
    )

    from app.security import ALLOWED_TEST_STAFF_EMAILS

    system_email, _ = _get_gmail_credentials()
    is_test_staff_inbox = lecturer_email.strip().lower() in ALLOWED_TEST_STAFF_EMAILS
    deliver_direct = bool(
        lecturer_email and (settings.allow_external_faculty_emails or is_test_staff_inbox)
    )
    actual_recipient = lecturer_email if deliver_direct else (system_email or lecturer_email or "quantrikhoa@ntu.edu.vn")

    routing_header = (
        ""
        if deliver_direct
        else f"[Chế độ kiểm thử an toàn — Thư thông báo dành cho Giảng viên {canonical_lec} ({lecturer_email or 'Khoa CNTT'})]\n\n"
    )

    body = (
        f"{routing_header}"
        f"Kính gửi Giảng viên {canonical_lec},\n\n"
        f"Hệ thống Thư ký ảo Khoa Công nghệ Thông tin (Trường Đại học Nha Trang) trân trọng thông báo "
        f"Thầy/Cô vừa nhận được một yêu cầu đăng ký lịch hẹn mới đang chờ phê duyệt:\n\n"
        f"- Mã lịch hẹn: #{appt['id']} (Trạng thái: Chờ phê duyệt)\n"
        f"- Sinh viên đăng ký: {appt['student_name']}{mssv_str}{sv_mail_str}\n"
        f"- Thời gian đề xuất: Ngày {appt['date']} lúc {appt['time_slot']} ({oh_label})\n"
        f"- Địa điểm dự kiến: {room_display}\n"
        f"- Nội dung sinh viên kính gửi Thầy/Cô:\n"
        f"  \"{appt['reason']}\"\n\n"
        f"Kính mời Thầy/Cô đăng nhập hệ thống Thư ký ảo Khoa CNTT (mục Quản lý lịch hẹn) để xem xét "
        f"và bấm Phê duyệt hoặc Từ chối. Lịch hẹn sẽ chỉ chính thức được xác nhận sau khi Thầy/Cô phê duyệt.\n\n"
        f"Trân trọng,\n"
        f"Thư ký ảo Khoa Công nghệ Thông tin — Trường Đại học Nha Trang"
    )

    try:
        return send_smtp_email(recipient=actual_recipient, subject=subject, body=body)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không gửi được email thông báo lịch hẹn mới qua SMTP: %s", exc)
        return log_email("outbound", actual_recipient, subject, body, status="pending_review")


def notify_student_appointment_reviewed(appt: dict[str, Any]) -> dict[str, Any] | None:
    """Gửi email thông báo cho sinh viên ngay khi giảng viên bấm Phê duyệt (lên lịch chính thức) hoặc Từ chối."""
    student_email = (appt.get("student_email") or "").strip().lower()
    system_email, _ = _get_gmail_credentials()
    if not student_email and not system_email:
        return None

    is_demo_fake_student = student_email == "an.nv.65cntt@ntu.edu.vn"
    deliver_to_student = bool(
        student_email
        and not is_demo_fake_student
        and (settings.allow_external_faculty_emails or student_email == "hao.nlp.65cntt@ntu.edu.vn")
    )
    actual_recipient = student_email if deliver_to_student else (system_email or student_email)
    if not actual_recipient:
        return None

    approved = appt.get("status") == "Approved"
    decision_vi = "ĐÃ ĐƯỢC PHÊ DUYỆT (CHÍNH THỨC LÊN LỊCH)" if approved else "CHƯA ĐƯỢC PHÊ DUYỆT (TỪ CHỐI)"
    subject = (
        f"[Khoa CNTT - ĐH Nha Trang] Lịch hẹn #{appt['id']} với GV {appt['lecturer_name']} "
        f"{'đã được phê duyệt' if approved else 'bị từ chối'}"
    )
    routing_header = (
        ""
        if deliver_to_student
        else f"[Chế độ kiểm thử — Thư thông báo kết quả gửi tới sinh viên {appt['student_name']} ({student_email or 'chưa rõ email'})]\n\n"
    )
    cal_line = (
        f"\n- Lưu ngay vào Google Calendar: {appt['google_calendar_url']}\n"
        if approved and appt.get("google_calendar_url")
        else ""
    )
    note_line = f"- Phản hồi của Giảng viên: {appt['lecturer_note']}\n" if appt.get("lecturer_note") else ""

    body = (
        f"{routing_header}"
        f"Xin chào {appt['student_name']},\n\n"
        f"Yêu cầu đặt lịch hẹn #{appt['id']} của bạn với Giảng viên {appt['lecturer_name']} vừa được cập nhật kết quả:\n\n"
        f"- Kết quả: {decision_vi}\n"
        f"- Thời gian: Ngày {appt['date']} lúc {appt['time_slot']}\n"
        f"- Nội dung hẹn: {appt['reason']}\n"
        f"{note_line}{cal_line}\n"
        f"Trân trọng,\n"
        f"Thư ký ảo Khoa Công nghệ Thông tin — Trường Đại học Nha Trang"
    )
    try:
        return send_smtp_email(recipient=actual_recipient, subject=subject, body=body)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không gửi được email báo kết quả duyệt lịch: %s", exc)
        return log_email("outbound", actual_recipient, subject, body, status="pending_review")


@tool
def book_appointment(
    lecturer_name: str,
    date: str,
    time_slot: str,
    reason: str = "",
) -> str:
    """
    Đặt yêu cầu lịch hẹn gặp một hoặc nhiều giảng viên Khoa CNTT.
    Hệ thống TỰ ĐỘNG LẤY Họ tên, MSSV, Email của người đang đăng nhập và tự tra cứu Phòng làm việc của giảng viên
    (KHÔNG BAO GIỜ cần hỏi người dùng họ tên, MSSV, email hay địa điểm phòng).
    Tham số:
    - lecturer_name: Tên một giảng viên hoặc nhiều giảng viên cách nhau bởi dấu phẩy / chữ 'và'
    - date: Ngày hẹn định dạng YYYY-MM-DD (ví dụ: 2026-12-24)
    - time_slot: Giờ hẹn định dạng HH:MM trong giờ hành chính Thứ 2-Thứ 6 (07:30-11:30 hoặc 13:30-17:00)
    - reason: Lý do/nội dung trao đổi cụ thể do người dùng cung cấp (BẮT BUỘC phải có; để trống nếu người dùng chưa nêu)
    """
    if not is_meaningful_appointment_reason(reason):
        return (
            "CHƯA THỂ ĐẶT LỊCH: Sinh viên chưa cung cấp lý do hoặc nội dung trao đổi cụ thể. "
            "Hãy yêu cầu sinh viên bổ sung rõ nội dung/vấn đề muốn trao đổi với giảng viên trước khi tạo lịch hẹn."
        )

    lecturer_targets = _split_lecturer_names(lecturer_name)
    if not lecturer_targets:
        return "CHƯA THỂ ĐẶT LỊCH: Vui lòng cung cấp tên giảng viên Khoa CNTT cần hẹn gặp."

    active_user = _turn_user_var.get()
    resolved_name = active_user["full_name"] if active_user else "Sinh viên Khoa CNTT"
    resolved_sid = active_user.get("student_id", "") if active_user else ""
    resolved_email = active_user.get("email", "") if active_user else ""
    resolved_uid = active_user.get("id") if (active_user and active_user.get("role") == "student") else None

    outputs: list[str] = []
    used_student_slots: set[tuple[str, str]] = set()

    for idx, target_lec in enumerate(lecturer_targets):
        chosen_date = date
        chosen_time = time_slot

        # Khi sinh viên đặt gặp NHIỀU giảng viên cùng lúc (TH 7), tự tách khung giờ kế tiếp để không tự trùng giờ
        if idx > 0:
            alt = suggest_available_slots(
                lecturer_name=target_lec,
                prefer_date=date,
                limit=1,
                exclude_student_slots=used_student_slots,
            )
            if alt:
                chosen_date = alt[0]["date"]
                chosen_time = alt[0]["time_slot"]

        polite_reason = polish_appointment_reason(reason, lecturer_name=target_lec, force=False)
        try:
            record = create_appointment(
                student_name=resolved_name,
                lecturer_name=target_lec,
                date_str=chosen_date,
                time_slot=chosen_time,
                reason=polite_reason,
                student_id=resolved_sid,
                student_email=resolved_email,
                student_user_id=resolved_uid,
            )
        except ValueError as exc:
            outputs.append(f"Không thể đặt lịch với '{target_lec}': {exc}")
            continue
        except Exception as exc:  # noqa: BLE001
            outputs.append(f"Lỗi khi lưu lịch hẹn với '{target_lec}': {exc}")
            continue

        used_student_slots.add((record["date"], record["time_slot"]))
        mail_rec = notify_lecturer_new_appointment(record)
        mail_note = (
            "Đã gửi thông báo trên hệ thống và gửi email thông báo tới Giảng viên."
            if mail_rec.get("status") == "sent"
            else "Đã gửi thông báo chờ duyệt trên hệ thống và ghi nhận thư thông báo cho Giảng viên."
        )
        outputs.append(
            f"Đã tạo yêu cầu lịch hẹn riêng #{record['id']} (Trạng thái: ĐANG CHỜ GIẢNG VIÊN PHÊ DUYỆT):\n"
            f"- Giảng viên: {record['lecturer_name']}\n"
            f"- Sinh viên : {record['student_name']}\n"
            f"- Thời gian đề xuất: {record['date']} lúc {record['time_slot']}\n"
            f"- Địa điểm dự kiến: {record.get('room', 'Tầng 7 Nhà Đa năng')}\n"
            f"- Lời nhắn lịch sự đã gửi tới Giảng viên: \"{record['reason']}\"\n"
            f"- Thông báo: {mail_note} Khi nào Giảng viên phê duyệt thì lịch mới chính thức được xác nhận."
        )

    return "\n\n---\n\n".join(outputs)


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
    Soạn và gửi email tới địa chỉ người nhận (tự động đính kèm chữ ký của tài khoản đang đăng nhập nếu chưa có).
    Nếu chưa cấu hình Gmail App Password trong .env, email sẽ được lưu ở chế độ mô phỏng cục bộ để kiểm thử.
    """
    active_user = _turn_user_var.get()
    final_body = body.strip()
    if active_user and active_user["full_name"].lower() not in final_body.lower():
        dept_str = f" — {active_user['department']}" if active_user.get("department") else ""
        final_body = (
            f"{final_body}\n\n--\n"
            f"{active_user['full_name']}{dept_str}\n"
            f"Email: {active_user['email']}"
        )

    try:
        record = send_smtp_email(recipient=recipient, subject=subject, body=final_body)
    except Exception as exc:  # noqa: BLE001
        log_email("outbound", recipient, subject, final_body, status="pending_review")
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
    get_my_appointments,
    check_lecturer_schedule,
    book_appointment,
    read_recent_emails,
    send_email,
]
