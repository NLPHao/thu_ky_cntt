r"""
Script kiểm thử LLM Hybrid Fallback (Ngày 1 - Tuần 1)
Kiểm tra:
  1. Gọi LLM chính (Groq) hoặc tự động fallback sang Local Ollama (qwen2.5:3b).
  2. Giả lập lỗi Groq API key sai để xác minh cơ chế fallback hoạt động ổn định.

Cách chạy:
  cd d:\thu_ky_cntt\backend
  .\venv\Scripts\python.exe test_llm.py
  .\venv\Scripts\python.exe test_llm.py --simulate-fallback
  .\venv\Scripts\python.exe test_llm.py --local-only
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

# Đảm bảo console Windows hiển thị tiếng Việt UTF-8 mượt mà
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from app.config import settings
from app.llm import invoke_with_fallback

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)

SYSTEM_PROMPT = (
    "Bạn là Thư ký ảo của Khoa Công nghệ Thông tin - Trường Đại học Nha Trang. "
    "Hãy trả lời ngắn gọn, lịch sự, chính xác bằng tiếng Việt."
)

TEST_PROMPT = (
    "Chào bạn! Hãy giới thiệu ngắn gọn (2-3 câu) về vai trò của bạn "
    "với tư cách là Thư ký ảo Khoa CNTT ĐH Nha Trang."
)


def run_test(title: str, force_local: bool = False, groq_key_override: str | None = None) -> bool:
    print(f"\n{'=' * 70}")
    print(f"TEST: {title}")
    print(f"{'=' * 70}")
    start = time.perf_counter()
    try:
        answer, provider = invoke_with_fallback(
            prompt=TEST_PROMPT,
            system_prompt=SYSTEM_PROMPT,
            force_local=force_local,
            groq_api_key_override=groq_key_override,
        )
        elapsed = time.perf_counter() - start
        print(f"[OK] Nguồn trả lời : {provider}")
        print(f"[OK] Thời gian     : {elapsed:.2f}s")
        print(f"\n--- Phản hồi ---\n{answer}\n")
        return True
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - start
        print(f"[LỖI] Không thể gọi cả Groq lẫn Local Ollama sau {elapsed:.2f}s.")
        print(f"Chi tiết: {type(exc).__name__}: {exc}")
        print("\nGợi ý kiểm tra nhanh:")
        print("  1. Kiểm tra file backend/.env đã có GROQ_API_KEY hợp lệ chưa.")
        print(f"  2. Kiểm tra Ollama đang chạy tại {settings.ollama_base_url} chưa.")
        print(f"  3. Kiểm tra đã tải model chưa: ollama pull {settings.ollama_model}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm thử LLM Hybrid Fallback (Groq -> Ollama)")
    parser.add_argument(
        "--simulate-fallback",
        action="store_true",
        help="Giả lập Groq bị lỗi (key sai) để kiểm chứng chuyển sang Local Ollama.",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Chỉ gọi trực tiếp Local Ollama (bỏ qua Groq).",
    )
    args = parser.parse_args()

    print("Cấu hình hiện tại:")
    print(f"  - Groq API Key : {'Đã cấu hình' if settings.has_valid_groq_key else 'Chưa cấu hình (sẽ dùng Ollama)'}")
    print(f"  - Groq Model   : {settings.groq_model}")
    print(f"  - Ollama URL   : {settings.ollama_base_url}")
    print(f"  - Ollama Model : {settings.ollama_model}")

    if args.local_only:
        ok = run_test("Gọi trực tiếp Local Ollama", force_local=True)
        return 0 if ok else 1

    ok_primary = run_test("Gọi chế độ Hybrid mặc định (Groq -> Ollama)")

    if args.simulate_fallback:
        ok_fallback = run_test(
            "Giả lập Groq lỗi (API key không hợp lệ) -> Ép fallback sang Ollama",
            groq_key_override="gsk_invalid_key_for_fallback_test",
        )
        return 0 if (ok_primary and ok_fallback) else 1

    return 0 if ok_primary else 1


if __name__ == "__main__":
    raise SystemExit(main())
