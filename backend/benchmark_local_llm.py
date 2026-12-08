r"""
Script đo kiểm thực nghiệm (Benchmark) các mô hình Local AI trên máy cá nhân (RTX 4GB VRAM):
So sánh qwen2.5:3b vs qwen3:4b trên 2 năng lực cốt lõi của Thư ký ảo Khoa CNTT:
  1. Hỏi đáp RAG tiếng Việt thực tế (đối chiếu điều kiện "đang cư trú tại Việt Nam" trong PDF scan 2026).
  2. Gọi công cụ (Tool Calling) — nền tảng bắt buộc cho AI Agent LangGraph ở Tuần 2.

Cách chạy:
  cd d:\thu_ky_cntt\backend
  .\venv\Scripts\python.exe benchmark_local_llm.py
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool

from app.llm import clean_model_output, get_ollama_llm
from app.rag.qa import RAG_SYSTEM_PROMPT, format_context
from app.rag.vectorstore import search_documents

logging.basicConfig(level=logging.WARNING, format="[%(levelname)s] %(message)s")

MODELS_TO_TEST = ["qwen2.5:3b", "qwen3:4b"]
OLLAMA_EXE = r"C:\Users\ASUS\AppData\Local\Programs\Ollama\ollama.exe"

RAG_QUESTION = (
    "Tôi đang định cư ở nước ngoài, tôi có đủ điều kiện đăng ký dự tuyển "
    "giảng viên Trường Đại học Nha Trang năm 2026 không? Hãy giải thích ngắn gọn lý do."
)

TOOL_QUESTION = (
    "Nhờ bạn đặt lịch hẹn giúp tôi gặp thầy Nguyễn Đình Hưng vào lúc 14:00 "
    "ngày 2026-12-15 để trao đổi về đề tài Thực tập chuyên ngành K65."
)


@tool
def rag_search(query: str) -> str:
    """Tra cứu quy chế, biểu mẫu, thông báo của Khoa CNTT ĐH Nha Trang."""
    return f"Kết quả tra cứu cho: {query}"


@tool
def book_appointment(lecturer_name: str, date: str, time_slot: str, reason: str) -> str:
    """Đặt lịch hẹn gặp giảng viên Khoa CNTT theo tên giảng viên, ngày (YYYY-MM-DD), giờ (HH:MM) và lý do."""
    return f"Đã ghi nhận lịch hẹn với {lecturer_name} lúc {time_slot} ngày {date}."


def get_ollama_ps() -> str:
    try:
        out = subprocess.check_output([OLLAMA_EXE, "ps"], text=True, timeout=5)
        return out.strip()
    except Exception:  # noqa: BLE001
        return "(Không đọc được ollama ps)"


def benchmark_model(model_name: str, rag_context: str) -> dict[str, object]:
    print(f"\n{'#' * 78}")
    print(f"ĐANG ĐO KIỂM LOCAL MODEL: {model_name}")
    print(f"{'#' * 78}")

    llm = get_ollama_llm(temperature=0.1, model=model_name, reasoning=False)

    # --- TEST 1: RAG tiếng Việt thực tế ---
    rag_user_prompt = (
        f"[TÀI LIỆU THAM KHẢO]\n{rag_context}\n\n"
        f"[CÂU HỎI CỦA NGƯỜI DÙNG]\n{RAG_QUESTION}"
    )
    t0 = time.perf_counter()
    rag_resp = llm.invoke(
        [SystemMessage(content=RAG_SYSTEM_PROMPT), HumanMessage(content=rag_user_prompt)]
    )
    rag_time = time.perf_counter() - t0
    rag_text = clean_model_output(str(rag_resp.content))
    rag_pass = ("cư trú" in rag_text.lower()) and (
        "không đủ" in rag_text.lower() or "chưa đủ" in rag_text.lower() or "không đáp ứng" in rag_text.lower()
    )

    print(f"\n[1. RAG Tiếng Việt] Thời gian: {rag_time:.2f}s | Đúng điều kiện cư trú: {'ĐẠT' if rag_pass else 'CHƯA ĐẠT'}")
    print(rag_text[:700] + ("..." if len(rag_text) > 700 else ""))

    # --- TEST 2: Native Tool Calling cho LangGraph Agent ---
    llm_with_tools = llm.bind_tools([rag_search, book_appointment])
    tool_sys = (
        "Bạn là Thư ký ảo Khoa CNTT ĐH Nha Trang. "
        "Hãy chọn đúng công cụ phù hợp để xử lý yêu cầu người dùng."
    )
    t1 = time.perf_counter()
    tool_resp = llm_with_tools.invoke(
        [SystemMessage(content=tool_sys), HumanMessage(content=TOOL_QUESTION)]
    )
    tool_time = time.perf_counter() - t1
    tool_calls = getattr(tool_resp, "tool_calls", []) or []
    tool_pass = any(
        tc.get("name") == "book_appointment"
        and "Hưng" in str(tc.get("args", {}))
        for tc in tool_calls
    )

    print(f"\n[2. Tool Calling] Thời gian: {tool_time:.2f}s | Gọi đúng tool: {'ĐẠT' if tool_pass else 'CHƯA ĐẠT'}")
    print(f"Tool calls: {tool_calls}")

    ps_info = get_ollama_ps()
    print(f"\n[Trạng thái VRAM/GPU (`ollama ps`)]:\n{ps_info}")

    return {
        "model": model_name,
        "rag_time": round(rag_time, 2),
        "rag_pass": rag_pass,
        "tool_time": round(tool_time, 2),
        "tool_pass": tool_pass,
    }


def main() -> int:
    print("Đang truy xuất sẵn ngữ cảnh RAG từ ChromaDB (dùng chung cho mọi model)...")
    docs = search_documents(RAG_QUESTION, k=6)
    rag_context = format_context(docs)
    print(f"Đã lấy {len(docs)} đoạn ngữ cảnh ({len(rag_context)} ký tự).")

    summary = [benchmark_model(m, rag_context) for m in MODELS_TO_TEST]

    print(f"\n{'=' * 78}")
    print("BẢNG TỔNG HỢP SO SÁNH LOCAL AI (RTX 4GB VRAM)")
    print(f"{'=' * 78}")
    print(f"{'Model':<16} | {'RAG (s)':<9} | {'RAG Chuẩn':<10} | {'Tool (s)':<9} | {'Tool Chuẩn':<10}")
    print("-" * 78)
    for row in summary:
        print(
            f"{row['model']:<16} | {row['rag_time']:<9} | "
            f"{('ĐẠT' if row['rag_pass'] else 'CHƯA ĐẠT'):<10} | "
            f"{row['tool_time']:<9} | "
            f"{('ĐẠT' if row['tool_pass'] else 'CHƯA ĐẠT'):<10}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
