"""AI Agent điều phối bằng LangGraph (tối ưu cho Local AI qwen2.5:3b + Fallback + MemorySaver)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agent.tools import (
    ALL_AGENT_TOOLS,
    get_turn_attachments,
    reset_turn_attachments,
)
from app.config import settings
from app.llm import clean_model_output, get_groq_llm, get_ollama_llm

logger = logging.getLogger(__name__)

_MEMORY = MemorySaver()

AGENT_SYSTEM_TEMPLATE = """Bạn là Thư ký ảo thông minh của Khoa Công nghệ Thông tin - Trường Đại học Nha Trang.
Hôm nay là: {today_str} ({weekday_vi}).
Vai trò người đang trò chuyện: {role_vi}.

Quy tắc làm việc bắt buộc:
1. Khi người dùng hỏi thông tin, quy chế, biểu mẫu, chương trình đào tạo, tuyển dụng hoặc thông báo của Khoa/Trường: LUÔN gọi `rag_search` trước. Nếu `rag_search` chưa có thông tin, gọi thêm `web_search`.
2. CHỈ gọi `check_lecturer_schedule` khi người dùng hỏi lịch rảnh/Office Hours của MỘT GIẢNG VIÊN CỤ THỂ (ví dụ: thầy Hưng, cô Tâm).
3. Khi người dùng yêu cầu đặt lịch hẹn:
   - Nếu đã đủ thông tin (tên giảng viên, ngày YYYY-MM-DD, giờ HH:MM, lý do), gọi ngay `book_appointment`.
   - Nếu thiếu ngày, giờ hoặc lý do, hãy hỏi lại ngắn gọn để đủ thông tin trước khi đặt.
4. Khi người dùng yêu cầu đọc hoặc gửi email: gọi `read_recent_emails` hoặc `send_email`.
5. Chỉ trả lời trung thực dựa trên dữ liệu công cụ trả về, trình bày rõ ràng bằng tiếng Việt, KHÔNG tự trộn thông tin từ tài liệu không liên quan và KHÔNG tự bịa số liệu hay quy định."""

WEEKDAYS_VI = {
    0: "Thứ Hai",
    1: "Thứ Ba",
    2: "Thứ Tư",
    3: "Thứ Năm",
    4: "Thứ Sáu",
    5: "Thứ Bảy",
    6: "Chủ Nhật",
}


def _build_bound_llm(mode: str):
    """Tạo LLM đã gắn Tools kèm Fallback thật cho chế độ hybrid / cloud."""
    local_bound = get_ollama_llm(temperature=0.1).bind_tools(ALL_AGENT_TOOLS)
    if mode == "local" or not settings.has_valid_groq_key:
        return local_bound

    cloud_bound = get_groq_llm(temperature=0.1).bind_tools(ALL_AGENT_TOOLS)
    if mode == "cloud":
        return cloud_bound.with_fallbacks([local_bound])
    # mode == "hybrid": ưu tiên Local Ollama, lỗi mới fallback sang Groq
    return local_bound.with_fallbacks([cloud_bound])


def build_agent_graph(mode: str | None = None):
    """Khởi tạo đồ thị LangGraph ReAct Agent gắn sẵn 4 nhóm Tools và MemorySaver."""
    active_mode = (mode or settings.llm_mode).strip().lower()
    llm_with_tools = _build_bound_llm(active_mode)

    def assistant_node(state: MessagesState) -> dict[str, Any]:
        response = llm_with_tools.invoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("assistant", assistant_node)
    builder.add_node("tools", ToolNode(ALL_AGENT_TOOLS))
    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")

    return builder.compile(checkpointer=_MEMORY)


# Cache graph theo chế độ + ghi nhớ vai trò gần nhất của mỗi thread_id
_GRAPH_CACHE: dict[str, Any] = {}
_THREAD_ROLES: dict[str, str] = {}


def get_agent_graph(mode: str | None = None):
    active_mode = (mode or settings.llm_mode).strip().lower()
    if active_mode not in _GRAPH_CACHE:
        _GRAPH_CACHE[active_mode] = build_agent_graph(mode=active_mode)
    return _GRAPH_CACHE[active_mode]


def run_agent_chat(
    message: str,
    thread_id: str = "default-session",
    role: str = "student",
    mode: str | None = None,
) -> dict[str, Any]:
    """
    Gửi 1 tin nhắn vào LangGraph AI Agent và nhận phản hồi hoàn chỉnh.
    Có giới hạn vòng lặp (recursion_limit=8) để tránh model nhỏ lặp tool vô hạn.
    """
    active_mode = (mode or settings.llm_mode).strip().lower()
    provider_label = (
        f"Groq Cloud ({settings.groq_model})"
        if active_mode == "cloud" and settings.has_valid_groq_key
        else f"Ollama Local ({settings.ollama_model})"
    )

    now = datetime.now()
    role_vi = "Giảng viên Khoa CNTT" if role == "lecturer" else "Sinh viên Khoa CNTT"
    system_prompt = AGENT_SYSTEM_TEMPLATE.format(
        today_str=now.strftime("%Y-%m-%d %H:%M"),
        weekday_vi=WEEKDAYS_VI[now.weekday()],
        role_vi=role_vi,
    )

    reset_turn_attachments()
    graph = get_agent_graph(mode=active_mode)
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": 8,
    }

    existing_state = graph.get_state(config)
    existing_messages = existing_state.values.get("messages", []) if existing_state.values else []
    input_messages: list[Any] = []
    if not existing_messages:
        input_messages.append(SystemMessage(content=system_prompt))
    elif _THREAD_ROLES.get(thread_id) != role:
        # Người dùng vừa chuyển đổi nhanh vai trò Sinh viên <-> Giảng viên trên cùng phiên
        input_messages.append(
            SystemMessage(content=f"Cập nhật ngữ cảnh: người đang trò chuyện hiện chuyển sang vai trò {role_vi}.")
        )
    _THREAD_ROLES[thread_id] = role
    input_messages.append(("user", message))

    start_idx = len(existing_messages)
    result = graph.invoke({"messages": input_messages}, config=config)

    new_messages = result["messages"][start_idx:]
    tools_used: list[str] = []
    for msg in new_messages:
        if isinstance(msg, ToolMessage) and msg.name and msg.name not in tools_used:
            tools_used.append(msg.name)

    final_reply = ""
    for msg in reversed(new_messages):
        if isinstance(msg, AIMessage) and msg.content:
            final_reply = clean_model_output(str(msg.content))
            break

    return {
        "reply": final_reply or "Xin lỗi, tôi chưa tạo được câu trả lời phù hợp.",
        "thread_id": thread_id,
        "provider": provider_label,
        "tools_used": tools_used,
        "attachments": get_turn_attachments(),
    }
