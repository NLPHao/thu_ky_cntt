"""FastAPI Backend cho Thư ký ảo Khoa CNTT (ĐH Nha Trang) — Xác thực Email NTU & Phân quyền RBAC 3 vai trò."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.agent import find_downloadable_file, run_agent_chat
from app.agent.tools import (
    notify_lecturer_new_appointment,
    notify_student_appointment_reviewed,
    polish_appointment_reason,
    read_inbox_emails,
    send_smtp_email,
)
from app.config import settings
from app.db import (
    authenticate_user,
    build_ics_content,
    change_user_password,
    create_appointment,
    create_password_reset_code,
    delete_chat_session,
    delete_rag_document,
    get_appointment_by_id,
    get_chat_messages,
    get_database_backend_info,
    get_lecturer_teaching_schedule,
    get_rag_document_by_id,
    get_sync_state,
    get_user_by_id,
    init_db,
    is_meaningful_appointment_reason,
    list_appointments,
    list_chat_sessions,
    list_email_logs,
    list_office_hours,
    list_rag_documents,
    list_users,
    register_student_user,
    review_appointment,
    set_chat_session_pinned,
    set_sync_state,
    suggest_available_slots,
    sync_existing_rag_docs_from_disk,
    verify_and_reset_password,
)
from app.rag.crawler import crawl_khoa_cntt_notices_async
from app.rag.ingest import SUPPORTED_EXTENSIONS, ingest_file
from app.rag.vectorstore import (
    delete_document_by_source_file,
    get_collection_stats,
    get_file_chunk_counts,
)
from app.security import create_access_token, decode_access_token

logger = logging.getLogger(__name__)

_ACTIVE_CHAT_COUNT = 0
_CRAWL_LOCK = asyncio.Lock()


# === Authentication & RBAC Dependencies ===
def _extract_bearer_user(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> dict[str, Any]:
    raw_token = ""
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
    elif token:
        raw_token = token.strip()

    if not raw_token:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập bằng email Trường Đại học Nha Trang.")

    payload = decode_access_token(raw_token)
    if payload is None:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")

    user = get_user_by_id(int(payload["uid"]))
    if user is None:
        raise HTTPException(status_code=401, detail="Tài khoản không còn tồn tại trong hệ thống.")
    return user


def require_roles(*allowed_roles: str):
    """Dependency kiểm soát phân quyền nghiêm ngặt theo vai trò (admin / lecturer / student)."""

    def _checker(current_user: dict[str, Any] = Depends(_extract_bearer_user)) -> dict[str, Any]:
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="Bạn không có quyền truy cập chức năng này.",
            )
        return current_user

    return _checker


# === Auto-Crawl nền ===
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
                    logger.info("[Auto-Crawl] Máy đang offline -> Bỏ qua lượt cào tự động.")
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
        logger.warning("Không thể đồng bộ metadata tài liệu lúc khởi động: %s", exc)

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
    title="Thư ký ảo Khoa CNTT (ĐH Nha Trang) — API",
    version="0.4.0",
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
class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=4)


class RegisterStudentRequest(BaseModel):
    email: str = Field(..., min_length=10)
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=2)
    student_id: str = ""


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5)


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5)
    code: str = Field(..., min_length=6, max_length=10)
    new_password: str = Field(..., min_length=6)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    thread_id: str = Field(default="default-session")


class AppointmentCreateRequest(BaseModel):
    student_name: str
    student_id: str = ""
    student_email: str = ""
    lecturer_name: str
    date: str
    time_slot: str
    reason: str
    auto_polish: bool = True


class AppointmentPolishRequest(BaseModel):
    reason: str = Field(..., min_length=2)
    lecturer_name: str = ""


class AppointmentReviewRequest(BaseModel):
    decision: Literal["Approved", "Rejected"]
    lecturer_note: str = ""


class EmailSendRequest(BaseModel):
    recipient: str
    subject: str
    body: str


# === Public Health & Auth Endpoints ===
@app.get("/api/health")
def health_check() -> dict[str, Any]:
    stats = get_collection_stats()
    last_crawl = get_sync_state("last_web_crawl")
    return {
        "status": "ok",
        "rag_stats": stats,
        "last_web_crawl": last_crawl["value"] if last_crawl else None,
        "auto_crawl_interval_hours": settings.auto_crawl_interval_hours,
        "database": get_database_backend_info(),
    }


@app.post("/api/auth/login")
def login_endpoint(payload: LoginRequest) -> dict[str, Any]:
    """Đăng nhập bằng email Trường Đại học Nha Trang (@ntu.edu.vn hoặc cntt@ntu.edu.vn)."""
    try:
        user = authenticate_user(payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    access_token = create_access_token(user)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user,
    }


@app.post("/api/auth/register")
def register_student_endpoint(
    payload: RegisterStudentRequest,
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Chỉ Quản trị Khoa mới có quyền cấp tài khoản Sinh viên Khoa CNTT (đuôi cntt@ntu.edu.vn)."""
    try:
        user = register_student_user(
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            student_id=payload.student_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "created": True,
        "user": user,
    }


@app.get("/api/auth/me")
def me_endpoint(current_user: dict[str, Any] = Depends(_extract_bearer_user)) -> dict[str, Any]:
    return {"user": current_user}


@app.post("/api/auth/forgot-password")
def forgot_password_endpoint(payload: ForgotPasswordRequest) -> dict[str, Any]:
    """Gửi mã xác nhận 6 chữ số về email trường để người dùng đặt lại mật khẩu."""
    try:
        user, code, expires_at = create_password_reset_code(payload.email, ttl_minutes=10)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    subject = "[Khoa CNTT - ĐH Nha Trang] Mã xác nhận đặt lại mật khẩu"
    body = (
        f"Xin chào {user['full_name']},\n\n"
        f"Hệ thống Thư ký ảo Khoa Công nghệ Thông tin (Trường Đại học Nha Trang) vừa nhận được yêu cầu đặt lại mật khẩu cho tài khoản {user['email']}.\n\n"
        f"Mã xác nhận của bạn là: {code}\n"
        f"Mã có hiệu lực trong vòng 10 phút (đến {expires_at.replace('T', ' ')}).\n\n"
        f"Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email này để đảm bảo an toàn tài khoản.\n\n"
        f"Trân trọng,\n"
        f"Văn phòng Khoa Công nghệ Thông tin — Trường Đại học Nha Trang"
    )
    try:
        email_record = send_smtp_email(recipient=user["email"], subject=subject, body=body)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Lỗi gửi email mã xác nhận đặt lại mật khẩu")
        raise HTTPException(
            status_code=502,
            detail="Không thể gửi email mã xác nhận lúc này. Vui lòng kiểm tra kết nối mạng và thử lại.",
        ) from exc

    delivery_status = email_record.get("status", "sent")
    return {
        "sent": True,
        "email": user["email"],
        "delivery_status": delivery_status,
        "expires_in_minutes": 10,
        "message": (
            f"Đã gửi mã xác nhận 6 chữ số đến {user['email']}. Vui lòng kiểm tra hộp thư (kể cả thư mục Spam) trong vòng 10 phút."
            if delivery_status == "sent"
            else f"Đã tạo mã xác nhận 6 chữ số cho {user['email']} ở chế độ cục bộ (hiệu lực 10 phút)."
        ),
    }


@app.post("/api/auth/reset-password")
def reset_password_endpoint(payload: ResetPasswordRequest) -> dict[str, Any]:
    """Xác minh mã 6 chữ số đã gửi qua email và cập nhật mật khẩu mới."""
    try:
        user = verify_and_reset_password(
            email=payload.email,
            code=payload.code,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "reset": True,
        "email": user["email"],
        "message": "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới ngay bây giờ.",
    }


@app.post("/api/auth/change-password")
def change_password_endpoint(
    payload: ChangePasswordRequest,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    """Đổi mật khẩu trực tiếp cho tài khoản đang đăng nhập."""
    try:
        change_user_password(
            user_id=current_user["id"],
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "changed": True,
        "message": "Đổi mật khẩu thành công.",
    }


@app.get("/api/users")
def get_users_endpoint(
    role: str | None = None,
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Chỉ Quản trị Khoa (admin) mới được xem danh sách toàn bộ tài khoản."""
    return {"items": list_users(role=role)}


# === TAB 1: Chat & File Download (student | lecturer | admin) ===
@app.post("/api/chat")
async def chat_endpoint(
    payload: ChatRequest,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    global _ACTIVE_CHAT_COUNT
    _ACTIVE_CHAT_COUNT += 1
    try:
        result = await asyncio.to_thread(
            run_agent_chat,
            message=payload.message,
            thread_id=payload.thread_id,
            role=current_user["role"],
            user_id=current_user["id"],
            mode=None,  # Luôn chạy theo cấu hình hệ thống (Local-First)
        )
        return result
    except Exception as exc:  # noqa: BLE001
        logger.exception("Lỗi trong /api/chat")
        raise HTTPException(status_code=500, detail="Hệ thống tạm thời gián đoạn, vui lòng thử lại.") from exc
    finally:
        _ACTIVE_CHAT_COUNT = max(0, _ACTIVE_CHAT_COUNT - 1)


@app.get("/api/chat/sessions")
def list_chat_sessions_endpoint(
    limit: int = 30,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    """Mỗi tài khoản chỉ thấy các phiên trò chuyện của chính mình."""
    return {"items": list_chat_sessions(user_id=current_user["id"], limit=limit)}


@app.get("/api/chat/sessions/{thread_id}/messages")
def get_chat_messages_endpoint(
    thread_id: str,
    limit: int = 100,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    # Kiểm tra quyền sở hữu phiên chat
    my_sessions = list_chat_sessions(user_id=current_user["id"], limit=200)
    if current_user["role"] != "admin" and not any(s["thread_id"] == thread_id for s in my_sessions):
        raise HTTPException(status_code=403, detail="Bạn không có quyền xem phiên trò chuyện này.")
    return {"thread_id": thread_id, "items": get_chat_messages(thread_id=thread_id, limit=limit)}


class PinSessionRequest(BaseModel):
    is_pinned: bool | None = None


@app.patch("/api/chat/sessions/{thread_id}/pin")
def pin_chat_session_endpoint(
    thread_id: str,
    payload: PinSessionRequest | None = None,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    my_sessions = list_chat_sessions(user_id=current_user["id"], limit=200)
    if current_user["role"] != "admin" and not any(s["thread_id"] == thread_id for s in my_sessions):
        raise HTTPException(status_code=403, detail="Bạn không có quyền ghim phiên trò chuyện này.")
    updated = set_chat_session_pinned(
        thread_id=thread_id,
        is_pinned=payload.is_pinned if payload else None,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên trò chuyện.")
    return {"item": updated}


@app.delete("/api/chat/sessions/{thread_id}")
def delete_chat_session_endpoint(
    thread_id: str,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    my_sessions = list_chat_sessions(user_id=current_user["id"], limit=200)
    if current_user["role"] != "admin" and not any(s["thread_id"] == thread_id for s in my_sessions):
        raise HTTPException(status_code=403, detail="Bạn không có quyền xóa phiên trò chuyện này.")
    deleted = delete_chat_session(thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên trò chuyện.")
    return {"deleted": True, "thread_id": thread_id}


@app.get("/api/files/download")
def download_file_endpoint(
    file: str = Query(..., description="Tên file gốc cần tải"),
    _: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> FileResponse:
    safe_name = Path(file).name
    if not safe_name or safe_name != file or any(ch in safe_name for ch in ("*", "?", "[", "]")):
        raise HTTPException(status_code=400, detail="Tên tệp tin không hợp lệ.")

    found = find_downloadable_file(safe_name)
    if found is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp tin yêu cầu.")

    return FileResponse(path=str(found), filename=found.name)


# === TAB 2: Lịch hẹn (student xem/đặt của mình; lecturer xem/duyệt của mình; admin toàn quyền) & Hộp thư Khoa (CHỈ admin) ===
@app.get("/api/lecturers")
def get_lecturers_endpoint(
    _: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    """Lấy danh sách giảng viên Khoa CNTT để hiển thị trong danh sách chọn đặt lịch hẹn."""
    lecturers = list_users(role="lecturer")
    return {
        "items": [
            {
                "id": u["id"],
                "full_name": u["full_name"],
                "email": u["email"],
                "department": u["department"],
            }
            for u in lecturers
        ]
    }


@app.get("/api/office-hours")
def get_office_hours_endpoint(
    lecturer_name: str | None = None,
    _: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    return {"items": list_office_hours(lecturer_name)}


@app.get("/api/lecturers/availability")
def get_lecturer_availability_endpoint(
    lecturer_name: str = Query(..., min_length=2),
    prefer_date: str | None = None,
    _: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    """Lấy lịch tiếp sinh viên, lịch giảng dạy (khung giờ bận) và 4 khung giờ trống gần nhất của giảng viên."""
    return {
        "office_hours": list_office_hours(lecturer_name),
        "teaching_schedule": get_lecturer_teaching_schedule(lecturer_name),
        "suggested_slots": suggest_available_slots(lecturer_name, prefer_date=prefer_date, limit=4),
    }


@app.get("/api/appointments")
def get_appointments_endpoint(
    lecturer_name: str | None = None,
    status: str | None = None,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    # Sinh viên chỉ xem lịch hẹn của chính mình; Giảng viên xem lịch của mình; Quản trị Khoa xem tất cả
    if current_user["role"] == "student":
        return {
            "items": list_appointments(
                status=status,
                student_user_id=current_user["id"],
                student_email=current_user["email"],
                student_name=current_user["full_name"],
            )
        }
    scoped_lecturer = lecturer_name if current_user["role"] == "admin" else current_user["full_name"]
    return {"items": list_appointments(lecturer_name=scoped_lecturer, status=status)}


@app.post("/api/appointments/polish-reason")
def polish_appointment_reason_endpoint(
    payload: AppointmentPolishRequest,
    _: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    """Viết lại nội dung xin hẹn gặp giảng viên sao cho trang trọng, lễ phép và lịch sự."""
    polished = polish_appointment_reason(
        raw_reason=payload.reason,
        lecturer_name=payload.lecturer_name,
        force=True,
    )
    return {"original": payload.reason, "polished": polished}


@app.post("/api/appointments")
def create_appointment_endpoint(
    payload: AppointmentCreateRequest,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> dict[str, Any]:
    if not is_meaningful_appointment_reason(payload.reason):
        raise HTTPException(
            status_code=400,
            detail="Vui lòng bổ sung rõ lý do hoặc nội dung cụ thể muốn trao đổi với giảng viên trước khi đặt lịch hẹn.",
        )

    # Nếu là sinh viên, bắt buộc dùng đúng họ tên / MSSV / email của tài khoản đang đăng nhập
    is_student = current_user["role"] == "student"
    final_reason = (
        polish_appointment_reason(payload.reason, lecturer_name=payload.lecturer_name, force=False)
        if payload.auto_polish
        else payload.reason.strip()
    )
    try:
        record = create_appointment(
            student_name=current_user["full_name"] if is_student else payload.student_name,
            lecturer_name=payload.lecturer_name,
            date_str=payload.date,
            time_slot=payload.time_slot,
            reason=final_reason,
            student_id=current_user["student_id"] if is_student else payload.student_id,
            student_email=current_user["email"] if is_student else payload.student_email,
            student_user_id=current_user["id"] if is_student else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    email_info = notify_lecturer_new_appointment(record)
    record["notification_status"] = email_info.get("status", "simulated")
    return {"item": record}


@app.post("/api/appointments/{appointment_id}/review")
def review_appointment_endpoint(
    appointment_id: int,
    payload: AppointmentReviewRequest,
    current_user: dict[str, Any] = Depends(require_roles("lecturer", "admin")),
) -> dict[str, Any]:
    existing = get_appointment_by_id(appointment_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy lịch hẹn #{appointment_id}.")
    if (
        current_user["role"] == "lecturer"
        and current_user["full_name"].lower() not in existing["lecturer_name"].lower()
    ):
        raise HTTPException(status_code=403, detail="Bạn chỉ có quyền duyệt lịch hẹn của chính mình.")

    updated = review_appointment(
        appointment_id=appointment_id,
        decision=payload.decision,
        lecturer_note=payload.lecturer_note,
    )
    if updated is not None:
        notify_student_appointment_reviewed(updated)
    return {"item": updated}


@app.get("/api/appointments/{appointment_id}/ics")
def download_appointment_ics_endpoint(
    appointment_id: int,
    current_user: dict[str, Any] = Depends(require_roles("student", "lecturer", "admin")),
) -> Response:
    appt = get_appointment_by_id(appointment_id)
    if appt is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy lịch hẹn #{appointment_id}.")
    if appt["status"] != "Approved":
        raise HTTPException(
            status_code=400,
            detail="Lịch hẹn đang chờ giảng viên phê duyệt nên chưa thể xuất tệp lịch.",
        )
    if current_user["role"] == "student":
        owns = (
            appt.get("student_user_id") == current_user["id"]
            or (appt.get("student_email") or "").lower() == current_user["email"].lower()
            or (appt.get("student_name") or "").lower() == current_user["full_name"].lower()
        )
        if not owns:
            raise HTTPException(status_code=403, detail="Bạn không có quyền tải lịch hẹn của người khác.")
    ics_body = build_ics_content(appt)
    return Response(
        content=ics_body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="lich_hen_{appointment_id}.ics"'},
    )


@app.get("/api/emails")
def get_emails_endpoint(
    limit: int = 10,
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    try:
        inbox = read_inbox_emails(limit=limit)
    except Exception as exc:  # noqa: BLE001
        inbox = [{"from": "Hệ thống", "to": "", "subject": "Ngoại tuyến", "snippet": str(exc), "source": "error"}]
    return {
        "inbox": inbox,
        "logs": list_email_logs(limit=limit),
    }


@app.post("/api/emails/send")
def send_email_endpoint(
    payload: EmailSendRequest,
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    try:
        record = send_smtp_email(
            recipient=payload.recipient,
            subject=payload.subject,
            body=payload.body,
        )
        return {"item": record}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Không thể gửi thư: {exc}") from exc


# === TAB 3: Kho tài liệu & Cập nhật tin Khoa (CHỈ admin — Quản trị Khoa) ===
@app.get("/api/rag/stats")
def rag_stats_endpoint(
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    stats = get_collection_stats()
    last_crawl = get_sync_state("last_web_crawl")
    return {
        **stats,
        "last_web_crawl": last_crawl["value"] if last_crawl else None,
    }


@app.get("/api/rag/documents")
def list_rag_documents_endpoint(
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    return {"items": list_rag_documents()}


@app.delete("/api/rag/documents/{doc_id}")
def delete_rag_document_endpoint(
    doc_id: int,
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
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
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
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
        uploaded_by=current_user["full_name"],
    )
    return {
        "filename": filename,
        "size_kb": round(len(content) / 1024, 1),
        "chunks": chunks,
        "uploaded_by": current_user["full_name"],
        "stats": get_collection_stats(),
    }


@app.post("/api/rag/crawl")
async def rag_crawl_endpoint(
    max_articles: int = Query(default=5, ge=1, le=20),
    _: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    if not await _has_internet():
        raise HTTPException(
            status_code=503,
            detail="Hiện chưa kết nối được tới cổng thông tin Khoa CNTT.",
        )
    return await _run_crawl_and_record(max_articles=max_articles)
