r"""
Script nạp dữ liệu & kiểm thử hỏi đáp RAG (Tuần 1 - Bước 2)

Cách chạy:
  cd d:\thu_ky_cntt\backend
  .\venv\Scripts\python.exe test_rag.py --ingest
  .\venv\Scripts\python.exe test_rag.py --query "Giờ tiếp sinh viên của Văn phòng Khoa CNTT là khi nào?"
  .\venv\Scripts\python.exe test_rag.py --interactive
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from app.config import settings
from app.rag import ask_rag, get_collection_stats, ingest_directory

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)

DEFAULT_TEST_QUERIES = [
    "Văn phòng Khoa Công nghệ Thông tin nằm ở đâu và làm việc vào khung giờ nào?",
    "Sinh viên K65 đi thực tập chuyên ngành cần nộp những hồ sơ gì và thời gian thực tập bao lâu?",
    "Nếu sinh viên muốn đặt lịch gặp giảng viên ngoài giờ Office Hours thì quy trình duyệt như thế nào?",
]


def run_query(question: str, k: int = 6, force_local: bool = False) -> None:
    print(f"\n{'=' * 75}")
    print(f"CÂU HỎI: {question}")
    print(f"{'=' * 75}")
    start = time.perf_counter()
    answer, provider, docs = ask_rag(question, k=k, force_local=force_local)
    elapsed = time.perf_counter() - start

    sources = sorted({str(d.metadata.get("source_file", "?")) for d in docs})
    print(f"[Nguồn LLM]   : {provider}")
    print(f"[Thời gian]   : {elapsed:.2f}s")
    print(f"[Top-{len(docs)} nguồn]: {', '.join(sources) if sources else 'Không có'}")
    print(f"\n--- Trả lời ---\n{answer}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Nạp tài liệu và kiểm thử RAG Khoa CNTT")
    parser.add_argument(
        "--ingest",
        action="store_true",
        help="Quét và nạp toàn bộ file (.pdf, .docx, .txt, .md) trong backend/data_raw/ vào ChromaDB.",
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Đặt một câu hỏi cụ thể cho hệ thống RAG.",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Mở chế độ chat hỏi đáp liên tục trên terminal.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=6,
        help="Số đoạn văn bản truy xuất từ ChromaDB (mặc định: 6).",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Chỉ dùng Local Ollama (bỏ qua Groq).",
    )
    args = parser.parse_args()

    if args.ingest:
        print(f"Đang nạp tài liệu từ: {settings.resolved_data_raw_dir}")
        start = time.perf_counter()
        results = ingest_directory()
        elapsed = time.perf_counter() - start
        print(f"\nHoàn tất nạp dữ liệu sau {elapsed:.2f}s:")
        for filename, count in results.items():
            print(f"  - {filename}: {count} chunks")

    stats = get_collection_stats()
    print(
        f"\n[ChromaDB] Hiện có {stats['total_chunks']} chunks "
        f"từ {stats['total_files']} file: {stats['files']}"
    )

    if stats["total_chunks"] == 0 and not args.ingest:
        print(
            "Kho tri thức đang trống. Hãy thêm tài liệu vào backend/data_raw/ "
            "và chạy lại với cờ --ingest."
        )
        return 0

    if args.interactive:
        print("\nChế độ hỏi đáp RAG (gõ 'exit' hoặc 'quit' để thoát):")
        while True:
            try:
                question = input("\nBạn hỏi > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nĐã thoát.")
                break
            if not question or question.lower() in {"exit", "quit", "q"}:
                break
            run_query(question, k=args.top_k, force_local=args.local_only)
        return 0

    if args.query:
        run_query(args.query, k=args.top_k, force_local=args.local_only)
        return 0

    if not args.ingest:
        for q in DEFAULT_TEST_QUERIES:
            run_query(q, k=args.top_k, force_local=args.local_only)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
