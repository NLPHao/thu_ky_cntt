"""AI Agent điều phối bằng LangGraph (Local AI qwen2.5:3b + Fallback + Lịch sử chat SQL bền vững)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agent.tools import (
    ALL_AGENT_TOOLS,
    get_turn_attachments,
    get_turn_extra_tools,
    reset_turn_attachments,
)
from app.config import settings
from app.db import (
    append_chat_message,
    ensure_chat_session,
    get_chat_messages,
    get_user_by_id,
)
from app.llm import clean_model_output, get_groq_llm, get_ollama_llm

logger = logging.getLogger(__name__)

_MEMORY = MemorySaver()

AGENT_SYSTEM_TEMPLATE = """Bạn là Thư ký ảo thông minh của Khoa Công nghệ Thông tin - Trường Đại học Nha Trang.
Hôm nay là: {today_str} ({weekday_vi}).
Tài khoản đang đăng nhập: {user_desc}.

Quy tắc làm việc bắt buộc:
1. Khi người dùng hỏi thông tin, quy chế, biểu mẫu, chương trình đào tạo, giảng viên, tuyển dụng hoặc thông báo của Khoa/Trường: LUÔN gọi `rag_search` trước. Nếu `rag_search` chưa có thông tin, gọi thêm `web_search`.
2. Khi người dùng hỏi xem lịch hẹn của bản thân (ví dụ: "tuần này tôi có lịch hẹn nào không", "hôm nay tôi có lịch gì", "xem toàn bộ lịch hẹn của tôi"): LUÔN gọi ngay `get_my_appointments` (TUYỆT ĐỐI KHÔNG hỏi lại tên giảng viên hay thông tin cá nhân) và trình bày rõ ràng theo thứ tự thời gian tăng dần.
3. Khi người dùng hỏi một giảng viên cụ thể rảnh lúc nào, chưa biết thời gian rảnh, hoặc muốn gặp giảng viên ngay trong ngày hôm nay: gọi `check_lecturer_schedule` rồi đề xuất rõ các khung giờ trống hợp lệ gần nhất.
4. Khi người dùng yêu cầu đặt lịch hẹn hoặc nhờ viết nội dung thư/tin nhắn:
   - Hệ thống ĐÃ TỰ ĐỘNG LẤY Họ tên, MSSV, Đơn vị và Email từ tài khoản đang đăng nhập, đồng thời tự biết Phòng làm việc của giảng viên. TUYỆT ĐỐI KHÔNG yêu cầu người dùng cung cấp lại tên, MSSV, email cá nhân hay địa điểm phòng.
   - Quy định tiếp sinh viên Khoa CNTT: Thứ 2 – Thứ 6, Sáng 07:30–11:30 và Chiều 13:30–17:00.
   - Chỉ hỏi bổ sung ngắn gọn nếu người dùng chưa nêu rõ 1 trong 3 thông tin: Tên giảng viên cần gặp, Ngày/Giờ hẹn, hoặc Lý do/Nội dung trao đổi cụ thể (không tự bịa lý do). Khi đủ 3 thông tin này, gọi ngay `book_appointment`.
   - Khi khung giờ bị trùng tiết dạy, đã có sinh viên đặt trước hoặc ngoài giờ hành chính, thông báo rõ nguyên nhân và đề xuất các khung giờ trống gần nhất từ kết quả công cụ.
5. {email_rule}
6. Chỉ trả lời trung thực dựa trên dữ liệu tìm được, trình bày rõ ràng bằng tiếng Việt kèm đầy đủ đường dẫn (URL) chính thức nếu có.
7. TUYỆT ĐỐI KHÔNG nhắc tên hàm kỹ thuật nội bộ (như rag_search, get_my_appointments, book_appointment) — hãy trả lời trực tiếp bằng thông tin đã tìm thấy."""

_EMAIL_TOOL_NAMES = {"read_recent_emails", "send_email"}
NON_ADMIN_AGENT_TOOLS = [t for t in ALL_AGENT_TOOLS if t.name not in _EMAIL_TOOL_NAMES]

WEEKDAYS_VI = {
    0: "Thứ Hai",
    1: "Thứ Ba",
    2: "Thứ Tư",
    3: "Thứ Năm",
    4: "Thứ Sáu",
    5: "Thứ Bảy",
    6: "Chủ Nhật",
}


def _build_bound_llm(mode: str, tools: list[Any]):
    """Tạo LLM đã gắn Tools kèm Fallback thật cho chế độ hybrid / cloud."""
    local_bound = get_ollama_llm(temperature=0.1).bind_tools(tools)
    if mode == "local" or not settings.has_valid_groq_key:
        return local_bound

    cloud_bound = get_groq_llm(temperature=0.1).bind_tools(tools)
    if mode == "cloud":
        return cloud_bound.with_fallbacks([local_bound])
    return local_bound.with_fallbacks([cloud_bound])


def build_agent_graph(mode: str | None = None, allow_email: bool = False):
    """Khởi tạo đồ thị LangGraph ReAct Agent gắn sẵn Tools theo phân quyền và MemorySaver."""
    active_mode = (mode or settings.llm_mode).strip().lower()
    active_tools = ALL_AGENT_TOOLS if allow_email else NON_ADMIN_AGENT_TOOLS
    llm_with_tools = _build_bound_llm(active_mode, active_tools)

    def assistant_node(state: MessagesState) -> dict[str, Any]:
        response = llm_with_tools.invoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("assistant", assistant_node)
    builder.add_node("tools", ToolNode(active_tools))
    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")

    return builder.compile(checkpointer=_MEMORY)


_GRAPH_CACHE: dict[tuple[str, bool], Any] = {}
_THREAD_ROLES: dict[str, str] = {}


def clear_memory_cache() -> None:
    """Xóa bộ nhớ RAM tạm (dùng để kiểm thử khả năng khôi phục lịch sử từ SQL sau restart)."""
    global _MEMORY
    _MEMORY = MemorySaver()
    _GRAPH_CACHE.clear()
    _THREAD_ROLES.clear()


def get_agent_graph(mode: str | None = None, allow_email: bool = False):
    active_mode = (mode or settings.llm_mode).strip().lower()
    cache_key = (active_mode, allow_email)
    if cache_key not in _GRAPH_CACHE:
        _GRAPH_CACHE[cache_key] = build_agent_graph(mode=active_mode, allow_email=allow_email)
    return _GRAPH_CACHE[cache_key]


def run_agent_chat(
    message: str,
    thread_id: str = "default-session",
    role: str = "student",
    user_id: int | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    """
    Gửi 1 tin nhắn vào LangGraph AI Agent, tự động khôi phục & lưu lịch sử hội thoại bền vững vào SQL.
    """
    active_mode = (mode or settings.llm_mode).strip().lower()
    provider_label = (
        f"Groq Cloud ({settings.groq_model})"
        if active_mode == "cloud" and settings.has_valid_groq_key
        else f"Ollama Local ({settings.ollama_model})"
    )

    user_info = get_user_by_id(user_id) if user_id is not None else None
    effective_role = user_info["role"] if user_info else role
    role_map = {
        "admin": "Quản trị Khoa CNTT",
        "lecturer": "Giảng viên Khoa CNTT",
        "student": "Sinh viên Khoa CNTT",
    }
    role_vi = role_map.get(effective_role, "Sinh viên Khoa CNTT")
    if user_info:
        sid_part = f", MSSV: {user_info['student_id']}" if user_info.get("student_id") else ""
        dept_part = f", đơn vị: {user_info['department']}" if user_info.get("department") else ""
        user_desc = f"{user_info['full_name']} ({role_vi}{sid_part}{dept_part}, email: {user_info['email']})"
    else:
        user_desc = role_vi

    now = datetime.now()
    can_use_email = effective_role == "admin"
    email_rule = (
        "Khi người dùng yêu cầu đọc hoặc gửi email hộp thư Khoa: gọi `read_recent_emails` hoặc `send_email`."
        if can_use_email
        else "Hộp thư chung của Văn phòng Khoa chỉ dành cho Quản trị Khoa; nếu người dùng yêu cầu đọc hoặc gửi email từ hộp thư Khoa, hãy lịch sự từ chối và hướng dẫn liên hệ Văn phòng Khoa."
    )
    system_prompt = AGENT_SYSTEM_TEMPLATE.format(
        today_str=now.strftime("%Y-%m-%d %H:%M"),
        weekday_vi=WEEKDAYS_VI[now.weekday()],
        user_desc=user_desc,
        email_rule=email_rule,
    )

    # Đảm bảo phiên chat tồn tại trong SQL
    ensure_chat_session(
        thread_id=thread_id,
        role=effective_role,
        user_id=user_id,
        first_message_preview=message,
    )

    reset_turn_attachments(user_info=user_info)
    graph = get_agent_graph(mode=active_mode, allow_email=can_use_email)
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": 8,
    }

    existing_state = graph.get_state(config)
    existing_messages = existing_state.values.get("messages", []) if existing_state.values else []
    input_messages: list[Any] = []

    if not existing_messages:
        input_messages.append(SystemMessage(content=system_prompt))
        # Khôi phục lịch sử chat trước đó từ SQL (nếu server vừa khởi động lại)
        saved_history = get_chat_messages(thread_id, limit=20)
        for item in saved_history:
            if item["sender"] == "user":
                input_messages.append(HumanMessage(content=item["content"]))
            elif item["sender"] == "assistant":
                input_messages.append(AIMessage(content=item["content"]))
    elif _THREAD_ROLES.get(thread_id) != effective_role:
        input_messages.append(
            SystemMessage(content=f"Cập nhật ngữ cảnh: người đang trò chuyện hiện chuyển sang {user_desc}.")
        )

    _THREAD_ROLES[thread_id] = effective_role
    input_messages.append(HumanMessage(content=message))

    # Lưu tin nhắn người dùng vào SQL ngay trước khi chạy
    append_chat_message(thread_id=thread_id, sender="user", content=message)

    start_idx = len(existing_messages) + len(input_messages) - 1
    result = graph.invoke({"messages": input_messages}, config=config)

    new_messages = result["messages"][start_idx:]
    tools_used: list[str] = []
    for msg in new_messages:
        if isinstance(msg, ToolMessage) and msg.name and msg.name not in tools_used:
            tools_used.append(msg.name)
    for extra in get_turn_extra_tools():
        if extra not in tools_used:
            tools_used.append(extra)

    final_reply = ""
    for msg in reversed(new_messages):
        if isinstance(msg, AIMessage) and msg.content:
            final_reply = clean_model_output(str(msg.content))
            break

    reply_text = final_reply or "Xin lỗi, tôi chưa tạo được câu trả lời phù hợp."
    attachments = get_turn_attachments()

    # Lưu phản hồi của AI Agent vào SQL bền vững
    append_chat_message(
        thread_id=thread_id,
        sender="assistant",
        content=reply_text,
        provider=provider_label,
        tools_used=tools_used,
        attachments=attachments,
    )

    return {
        "reply": reply_text,
        "thread_id": thread_id,
        "provider": provider_label,
        "tools_used": tools_used,
        "attachments": attachments,
    }
