r"""
Script kiểm thử LLM theo kiến trúc Local-First (Ollama chính mặc định, Groq tùy chọn đối chứng).

Cách chạy:
  cd d:\thu_ky_cntt\backend
  .\venv\Scripts\python.exe test_llm.py
  .\venv\Scripts\python.exe test_llm.py --mode cloud --simulate-fallback
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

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


def run_test(
    title: str,
    mode: str | None = None,
    ollama_model: str | None = None,
    groq_key_override: str | None = None,
) -> bool:
    print(f"\n{'=' * 72}")
    print(f"TEST: {title}")
    print(f"{'=' * 72}")
    start = time.perf_counter()
    try:
        answer, provider = invoke_with_fallback(
            prompt=TEST_PROMPT,
            system_prompt=SYSTEM_PROMPT,
            mode=mode,
            ollama_model=ollama_model,
            groq_api_key_override=groq_key_override,
        )
        elapsed = time.perf_counter() - start
        print(f"[OK] Nguồn trả lời : {provider}")
        print(f"[OK] Thời gian     : {elapsed:.2f}s")
        print(f"\n--- Phản hồi ---\n{answer}\n")
        return True
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - start
        print(f"[LỖI] Gọi LLM thất bại sau {elapsed:.2f}s: {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm thử LLM Local-First (Ollama chính)")
    parser.add_argument(
        "--mode",
        choices=["local", "hybrid", "cloud"],
        default=None,
        help="Ghi đè chế độ chạy LLM (mặc định đọc LLM_MODE từ .env).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Chỉ định nhanh model Ollama để test (ví dụ: qwen3:4b hoặc qwen2.5:3b).",
    )
    parser.add_argument(
        "--simulate-fallback",
        action="store_true",
        help="Giả lập lỗi Groq API key để kiểm chứng fallback về Local Ollama.",
    )
    args = parser.parse_args()

    effective_mode = args.mode or settings.llm_mode
    effective_ollama = args.model or settings.ollama_model
    print("Cấu hình hiện tại (Local-First):")
    print(f"  - LLM Mode     : {effective_mode}")
    print(f"  - Ollama Model : {effective_ollama} (num_ctx={settings.ollama_num_ctx})")
    print(f"  - Ollama URL   : {settings.ollama_base_url}")
    print(f"  - Groq Cloud   : {settings.groq_model} ({'Sẵn sàng' if settings.has_valid_groq_key else 'Chưa cấu hình'})")

    ok_primary = run_test(
        f"Chạy chế độ '{effective_mode}'",
        mode=effective_mode,
        ollama_model=effective_ollama,
    )

    if args.simulate_fallback:
        ok_fb = run_test(
            "Giả lập Groq lỗi (key sai) -> Ép fallback về Local Ollama",
            mode="cloud",
            ollama_model=effective_ollama,
            groq_key_override="gsk_invalid_key_for_fallback_test",
        )
        return 0 if (ok_primary and ok_fb) else 1

    return 0 if ok_primary else 1


if __name__ == "__main__":
    raise SystemExit(main())
