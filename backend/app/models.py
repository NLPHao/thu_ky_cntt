"""Các bảng cơ sở dữ liệu SQL (SQLAlchemy 2.0 ORM) cho Thư ký ảo Khoa CNTT (ĐH Nha Trang).
Sử dụng Unicode / UnicodeText để tương thích tuyệt đối tiếng Việt (NVARCHAR / NVARCHAR(MAX) trên SQL Server)
cũng như SQLite, PostgreSQL và MySQL thông qua DATABASE_URL.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Float, ForeignKey, Integer, Unicode, UnicodeText
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    """Bảng tài khoản người dùng (Sinh viên / Giảng viên / Quản trị Khoa)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(Unicode(80), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    email: Mapped[str] = mapped_column(Unicode(150), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Unicode(255), default="", nullable=False)
    role: Mapped[str] = mapped_column(Unicode(30), nullable=False, default="student")  # student | lecturer | admin
    student_id: Mapped[str] = mapped_column(Unicode(40), default="", nullable=False)
    department: Mapped[str] = mapped_column(Unicode(150), default="Khoa Công nghệ Thông tin", nullable=False)
    created_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)

    office_hours: Mapped[list["OfficeHour"]] = relationship(back_populates="lecturer_user")
    chat_sessions: Mapped[list["ChatSession"]] = relationship(back_populates="user")


class OfficeHour(Base):
    """Khung giờ tiếp sinh viên cố định hằng tuần của giảng viên."""

    __tablename__ = "office_hours"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lecturer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    lecturer_name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    lecturer_email: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Thứ 2 .. 6=Chủ nhật
    start_time: Mapped[str] = mapped_column(Unicode(10), nullable=False)  # HH:MM
    end_time: Mapped[str] = mapped_column(Unicode(10), nullable=False)  # HH:MM
    room: Mapped[str] = mapped_column(Unicode(150), nullable=False)

    lecturer_user: Mapped[User | None] = relationship(back_populates="office_hours")


class Appointment(Base):
    """Bảng quản lý lịch hẹn gặp giảng viên (tự duyệt Office Hours / Pending HITL)."""

    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    lecturer_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    student_name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    student_id: Mapped[str] = mapped_column(Unicode(40), default="", nullable=False)
    student_email: Mapped[str] = mapped_column(Unicode(150), default="", nullable=False)
    lecturer_name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    date: Mapped[str] = mapped_column(Unicode(16), nullable=False, index=True)  # YYYY-MM-DD
    time_slot: Mapped[str] = mapped_column(Unicode(10), nullable=False)  # HH:MM
    reason: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    status: Mapped[str] = mapped_column(Unicode(20), nullable=False, index=True)  # Approved | Pending | Rejected
    is_office_hours: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lecturer_note: Mapped[str] = mapped_column(UnicodeText, default="", nullable=False)
    created_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)


class ChatSession(Base):
    """Phiên trò chuyện bền vững (tắt server bật lại vẫn giữ nguyên lịch sử)."""

    __tablename__ = "chat_sessions"

    thread_id: Mapped[str] = mapped_column(Unicode(100), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(Unicode(30), nullable=False, default="student")
    title: Mapped[str] = mapped_column(Unicode(200), nullable=False, default="Cuộc trò chuyện mới")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(Unicode(32), nullable=False, index=True)

    user: Mapped[User | None] = relationship(back_populates="chat_sessions")
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    """Từng tin nhắn trong phiên trò chuyện kèm metadata công cụ và file đính kèm."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.thread_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender: Mapped[str] = mapped_column(Unicode(20), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    provider: Mapped[str] = mapped_column(Unicode(100), default="", nullable=False)
    tools_used_json: Mapped[str] = mapped_column(UnicodeText, default="[]", nullable=False)
    attachments_json: Mapped[str] = mapped_column(UnicodeText, default="[]", nullable=False)
    created_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class RagDocument(Base):
    """Quản lý siêu dữ liệu các tài liệu đã nạp vào kho tri thức ChromaDB."""

    __tablename__ = "rag_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(Unicode(255), unique=True, nullable=False, index=True)
    file_path: Mapped[str] = mapped_column(UnicodeText, default="", nullable=False)
    file_type: Mapped[str] = mapped_column(Unicode(20), default="", nullable=False)
    source_type: Mapped[str] = mapped_column(Unicode(40), default="local_file", nullable=False)
    uploaded_by: Mapped[str] = mapped_column(Unicode(120), default="Hệ thống", nullable=False)
    size_kb: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_ocr: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)


class EmailLog(Base):
    """Nhật ký các email đã gửi hoặc lưu mô phỏng cục bộ."""

    __tablename__ = "email_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    direction: Mapped[str] = mapped_column(Unicode(30), nullable=False)
    recipient: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    subject: Mapped[str] = mapped_column(Unicode(255), nullable=False)
    body: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    status: Mapped[str] = mapped_column(Unicode(30), nullable=False)
    created_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)


class SyncState(Base):
    """Lưu trạng thái đồng bộ hệ thống (thời điểm tự động cào web Khoa CNTT gần nhất)."""

    __tablename__ = "sync_state"

    key: Mapped[str] = mapped_column(Unicode(80), primary_key=True)
    value: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    updated_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)


class PasswordResetCode(Base):
    """Lưu mã xác nhận 6 chữ số (OTP) đặt lại mật khẩu gửi qua email (hiệu lực 10 phút)."""

    __tablename__ = "password_reset_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    email: Mapped[str] = mapped_column(Unicode(150), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(Unicode(128), nullable=False)
    expires_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[str] = mapped_column(Unicode(32), nullable=False)
