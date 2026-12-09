"""FastAPI Backend cho Thư ký ảo Khoa CNTT (ĐH Nha Trang) — Local-First AI Agent + SQLAlchemy SQL."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.agent import find_downloadable_file, run_agent_chat
from app.agent.tools import read_inbox_emails, send_smtp_email
from app.config import settings
from app.db import (
    build_ics_content,
    create_appointment,
    delete_chat_session,
    delete_rag_document,
    get_appointment_by_id,
    get_chat_messages,
    get_database_backend_info,
    get_rag_document_by_id,
    get_sync_state,
    init_db,
    list_appointments,
    list_chat_sessions,
    list_email_logs,
    list_office_hours,
    list_rag_documents,
    list_users,
    review_appointment,
    set_sync_state,
    sync_existing_rag_docs_from_disk,
)
from app.rag.crawler import crawl_khoa_cntt_notices_async
from app.rag.ingest import SUPPORTED_EXTENSIONS, ingest_file
from app.rag.vectorstore import (
    delete_document_by_source_file,
    get_collection_stats,
    get_file_chunk_counts,
)

logger = logging.getLogger(__name__)

_ACTIVE_CHAT_COUNT = 0
_CRAWL_LOCK = asyncio.Lock()


async def _has_internet(url: str = "https://khoacntt.ntu.edu.vn") -> bool:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.head(url, follow_redirects=True)
            return resp.status_code < 500
    except Exception:  # noqa: BLE001
        return False


async def _run_crawl_and_record(max_articles: int = 5) -> dict[str, Any]:
    async with _CRAWL_LOCK:
        records = await crawl_khoa_cntt_notices_async(max_articles=max_articles, ingest=True)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        set_sync_state("last_web_crawl", now_str)
        set_sync_state("last_web_crawl_count", str(len(records)))
        return {
            "crawled_pages": len(records),
            "updated_at": now_str,
            "records": records,
        }


async def _periodic_crawl_loop() -> None:
    interval_hours = settings.auto_crawl_interval_hours
    if interval_hours <= 0:
        return

    await asyncio.sleep(60)
    while True:
        try:
            if _ACTIVE_CHAT_COUNT > 0:
                await asyncio.sleep(30)
                continue

            last_sync = get_sync_state("last_web_crawl")
            should_crawl = True
            if last_sync:
                last_dt = datetime.strptime(last_sync["value"], "%Y-%m-%d %H:%M:%S")
                elapsed_hours = (datetime.now() - last_dt).total_seconds() / 3600
                should_crawl = elapsed_hours >= interval_hours

            if should_crawl:
                if await _has_internet():
                    logger.info("[Auto-Crawl] Phát hiện có mạng -> Đang tự động cập nhật thông báo Khoa CNTT...")
                    res = await _run_crawl_and_record(max_articles=4)
                    logger.info("[Auto-Crawl] Hoàn tất cập nhật %d trang.", res["crawled_pages"])
                else:
                    logger.info("[Auto-Crawl] Máy đang offline -> Bỏ qua lượt cào tự động, giữ nguyên dữ liệu local.")
        except asyncio.CancelledError:
            break
        except Exception as exc:  # noqa: BLE001
            logger.warning("[Auto-Crawl] Lỗi nhẹ trong tác vụ nền (bỏ qua): %s", exc)

        await asyncio.sleep(max(1, interval_hours) * 3600)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    try:
        sync_existing_rag_docs_from_disk(get_file_chunk_counts())
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không thể đồng bộ metadata RAG lúc khởi động: %s", exc)

    crawl_task = asyncio.create_task(_periodic_crawl_loop())
    try:
        yield
    finally:
        crawl_task.cancel()
        try:
            await crawl_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Thư ký ảo Khoa CNTT (ĐH Nha Trang) — Local AI Agent + SQL API",
    version="0.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# === Schemas ===
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Nội dung câu hỏi hoặc yêu cầu.")
    thread_id: str = Field(default="default-session", description="ID phiên trò chuyện để lưu lịch sử SQL.")
    role: Literal["student", "lecturer"] = Field(default="student", description="Vai trò người dùng.")
    user_id: int | None = Field(default=None, description="ID tài khoản từ bảng SQL users (tùy chọn).")
    mode: Literal["local", "hybrid", "cloud"] | None = Field(
        default=None, description="Tùy chọn ghi đè chế độ LLM (mặc định đọc từ .env)."
    )


class AppointmentCreateRequest(BaseModel):
    student_name: str
    student_id: str = ""
    student_email: str = ""
    student_user_id: int | None = None
    lecturer_name: str
    date: str
    time_slot: str
    reason: str


class AppointmentReviewRequest(BaseModel):
    decision: Literal["Approved", "Rejected"]
    lecturer_note: str = ""


class EmailSendRequest(BaseModel):
    recipient: str
    subject: str
    body: str


# === Health & Users ===
@app.get("/api/health")
def health_check() -> dict[str, Any]:
    stats = get_collection_stats()
    last_crawl = get_sync_state("last_web_crawl")
    return {
        "status": "ok",
        "llm_mode": settings.llm_mode,
        "ollama_model": settings.ollama_model,
        "embed_model": settings.ollama_embed_model,
        "database": get_database_backend_info(),
        "rag_stats": stats,
        "last_web_crawl": last_crawl["value"] if last_crawl else None,
        "auto_crawl_interval_hours": settings.auto_crawl_interval_hours,
    }


@app.get("/api/users")
def get_users_endpoint(role: str | None = None) -> dict[str, Any]:
    """Lấy danh sách tài khoản Sinh viên / Giảng viên từ bảng SQL users."""
    return {"items": list_users(role=role)}


# === Chat & Persistent History ===
@app.post("/api/chat")
async def chat_endpoint(payload: ChatRequest) -> dict[str, Any]:
    global _ACTIVE_CHAT_COUNT
    _ACTIVE_CHAT_COUNT += 1
    try:
        result = await asyncio.to_thread(
            run_agent_chat,
            message=payload.message,
            thread_id=payload.thread_id,
            role=payload.role,
            user_id=payload.user_id,
            mode=payload.mode,
        )
        return result
    except Exception as exc:  # noqa: BLE001
        logger.exception("Lỗi trong /api/chat")
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý AI Agent: {exc}") from exc
    finally:
        _ACTIVE_CHAT_COUNT = max(0, _ACTIVE_CHAT_COUNT - 1)


@app.get("/api/chat/sessions")
def list_chat_sessions_endpoint(user_id: int | None = None, limit: int = 30) -> dict[str, Any]:
    """Liệt kê các phiên trò chuyện đã lưu bền vững trong SQL."""
    return {"items": list_chat_sessions(user_id=user_id, limit=limit)}


@app.get("/api/chat/sessions/{thread_id}/messages")
def get_chat_messages_endpoint(thread_id: str, limit: int = 100) -> dict[str, Any]:
    """Đọc toàn bộ lịch sử tin nhắn của một phiên trò chuyện từ SQL."""
    return {"thread_id": thread_id, "items": get_chat_messages(thread_id=thread_id, limit=limit)}


@app.delete("/api/chat/sessions/{thread_id}")
def delete_chat_session_endpoint(thread_id: str) -> dict[str, Any]:
    deleted = delete_chat_session(thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy phiên trò chuyện '{thread_id}'.")
    return {"deleted": True, "thread_id": thread_id}


# === Appointments & HITL ===
@app.get("/api/office-hours")
def get_office_hours_endpoint(lecturer_name: str | None = None) -> dict[str, Any]:
    return {"items": list_office_hours(lecturer_name)}


@app.get("/api/appointments")
def get_appointments_endpoint(
    lecturer_name: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    return {"items": list_appointments(lecturer_name=lecturer_name, status=status)}


@app.post("/api/appointments")
def create_appointment_endpoint(payload: AppointmentCreateRequest) -> dict[str, Any]:
    try:
        record = create_appointment(
            student_name=payload.student_name,
            lecturer_name=payload.lecturer_name,
            date_str=payload.date,
            time_slot=payload.time_slot,
            reason=payload.reason,
            student_id=payload.student_id,
            student_email=payload.student_email,
            student_user_id=payload.student_user_id,
        )
        return {"item": record}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/appointments/{appointment_id}/review")
def review_appointment_endpoint(
    appointment_id: int,
    payload: AppointmentReviewRequest,
) -> dict[str, Any]:
    updated = review_appointment(
        appointment_id=appointment_id,
        decision=payload.decision,
        lecturer_note=payload.lecturer_note,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy lịch hẹn #{appointment_id}.")
    return {"item": updated}


@app.get("/api/appointments/{appointment_id}/ics")
def download_appointment_ics_endpoint(appointment_id: int) -> Response:
    appt = get_appointment_by_id(appointment_id)
    if appt is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy lịch hẹn #{appointment_id}.")
    ics_body = build_ics_content(appt)
    return Response(
        content=ics_body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="lich_hen_{appointment_id}.ics"'},
    )


# === Emails ===
@app.get("/api/emails")
def get_emails_endpoint(limit: int = 10) -> dict[str, Any]:
    try:
        inbox = read_inbox_emails(limit=limit)
    except Exception as exc:  # noqa: BLE001
        inbox = [{"from": "system", "to": "", "subject": "Offline", "snippet": str(exc), "source": "error"}]
    return {
        "inbox": inbox,
        "logs": list_email_logs(limit=limit),
    }


@app.post("/api/emails/send")
def send_email_endpoint(payload: EmailSendRequest) -> dict[str, Any]:
    try:
        record = send_smtp_email(
            recipient=payload.recipient,
            subject=payload.subject,
            body=payload.body,
        )
        return {"item": record}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Không thể gửi email: {exc}") from exc


# === RAG Documents & Upload/Crawl/Download ===
@app.get("/api/rag/stats")
def rag_stats_endpoint() -> dict[str, Any]:
    stats = get_collection_stats()
    last_crawl = get_sync_state("last_web_crawl")
    return {
        **stats,
        "last_web_crawl": last_crawl["value"] if last_crawl else None,
    }


@app.get("/api/rag/documents")
def list_rag_documents_endpoint() -> dict[str, Any]:
    """Lấy danh sách tài liệu RAG kèm siêu dữ liệu (người upload, kích thước, số chunk, OCR) từ SQL."""
    return {"items": list_rag_documents()}


@app.delete("/api/rag/documents/{doc_id}")
def delete_rag_document_endpoint(doc_id: int) -> dict[str, Any]:
    """Xóa đồng bộ 1 tài liệu khỏi cả ChromaDB và bảng SQL rag_documents."""
    doc = get_rag_document_by_id(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tài liệu #{doc_id}.")
    removed_chunks = delete_document_by_source_file(doc["filename"])
    delete_rag_document(doc_id)
    return {
        "deleted": True,
        "filename": doc["filename"],
        "removed_chunks": removed_chunks,
    }


@app.post("/api/rag/upload")
async def rag_upload_endpoint(
    file: UploadFile = File(...),
    uploaded_by: str = Form(default="Giảng viên / Quản trị"),
) -> dict[str, Any]:
    """Upload file .pdf / .docx / .txt / .md, nạp ChromaDB (kèm OCR nếu scan) và lưu vào SQL rag_documents."""
    filename = Path(file.filename or "").name
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Định dạng '{ext}' không được hỗ trợ. Chỉ nhận: {sorted(SUPPORTED_EXTENSIONS)}",
        )

    save_dir = settings.resolved_data_raw_dir / "uploaded"
    save_dir.mkdir(parents=True, exist_ok=True)
    dest_path = save_dir / filename
    content = await file.read()
    dest_path.write_bytes(content)

    chunks = await asyncio.to_thread(
        ingest_file,
        dest_path,
        source_type="upload",
        uploaded_by=uploaded_by,
    )
    return {
        "filename": filename,
        "size_kb": round(len(content) / 1024, 1),
        "chunks": chunks,
        "uploaded_by": uploaded_by,
        "stats": get_collection_stats(),
    }


@app.post("/api/rag/crawl")
async def rag_crawl_endpoint(max_articles: int = Query(default=5, ge=1, le=20)) -> dict[str, Any]:
    if not await _has_internet():
        raise HTTPException(
            status_code=503,
            detail="Máy hiện đang không có kết nối mạng tới khoacntt.ntu.edu.vn.",
        )
    return await _run_crawl_and_record(max_articles=max_articles)


@app.get("/api/files/download")
def download_file_endpoint(file: str = Query(..., description="Tên file gốc cần tải trong data_raw/")) -> FileResponse:
    safe_name = Path(file).name
    if not safe_name or safe_name != file or any(ch in safe_name for ch in ("*", "?", "[", "]")):
        raise HTTPException(status_code=400, detail="Tên file không hợp lệ.")

    found = find_downloadable_file(safe_name)
    if found is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy file '{safe_name}' trong kho tài liệu.")

    return FileResponse(path=str(found), filename=found.name)
