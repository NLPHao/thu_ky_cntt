"""AI Agent điều phối bằng LangGraph (tối ưu cho Local AI qwen2.5:3b + MemorySaver)."""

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
from app.llm import clean_model_output, get_primary_chat_model

logger = logging.getLogger(__name__)

_MEMORY = MemorySaver()

AGENT_SYSTEM_TEMPLATE = """Bạn là Thư ký ảo thông minh của Khoa Công nghệ Thông tin - Trường Đại học Nha Trang.
Hôm nay là: {today_str} ({weekday_vi}).
Vai trò người đang trò chuyện: {role_vi}.

Quy tắc làm việc bắt buộc:
1. Khi người dùng hỏi thông tin, quy chế, biểu mẫu, chương trình đào tạo, tuyển dụng hoặc thông báo của Khoa/Trường: LUÔN gọi `rag_search` trước. Nếu `rag_search` chưa có tin mới, gọi thêm `web_search`.
2. Khi người dùng hỏi lịch rảnh/Office Hours của giảng viên: gọi `check_lecturer_schedule`.
3. Khi người dùng yêu cầu đặt lịch hẹn:
   - Nếu đã đủ thông tin (tên giảng viên, ngày YYYY-MM-DD, giờ HH:MM, lý do), gọi ngay `book_appointment`.
   - Nếu thiếu ngày, giờ hoặc lý do, hãy hỏi lại ngắn gọn để đủ thông tin trước khi đặt.
4. Khi người dùng yêu cầu đọc hoặc gửi email: gọi `read_recent_emails` hoặc `send_email`.
5. Chỉ trả lời trung thực dựa trên dữ liệu công cụ trả về, trình bày rõ ràng bằng tiếng Việt, nêu rõ tên nguồn tài liệu nếu có. Không tự bịa số liệu hay quy định."""

WEEKDAYS_VI = {
    0: "Thứ Hai",
    1: "Thứ Ba",
    2: "Thứ Tư",
    3: "Thứ Năm",
    4: "Thứ Sáu",
    5: "Thứ Bảy",
    6: "Chủ Nhật",
}


def build_agent_graph(mode: str | None = None):
    """Khởi tạo đồ thị LangGraph ReAct Agent gắn sẵn 4 nhóm Tools và MemorySaver."""
    llm = get_primary_chat_model(temperature=0.1, mode=mode)
    llm_with_tools = llm.bind_tools(ALL_AGENT_TOOLS)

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


# Cache graph mặc định theo chế độ để giữ nguyên bộ nhớ hội thoại trong MemorySaver
_GRAPH_CACHE: dict[str, Any] = {}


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

    Returns:
        dict gồm: reply, thread_id, provider, tools_used, attachments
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
    config = {"configurable": {"thread_id": thread_id}}

    # Kiểm tra xem thread đã có SystemMessage chưa; nếu chưa thì chèn ở lượt đầu
    existing_state = graph.get_state(config)
    existing_messages = existing_state.values.get("messages", []) if existing_state.values else []
    input_messages: list[Any] = []
    if not existing_messages:
        input_messages.append(SystemMessage(content=system_prompt))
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
