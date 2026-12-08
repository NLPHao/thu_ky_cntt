r"""
Script cào thông báo web Khoa CNTT (ĐH Nha Trang) bằng Crawl4AI và tự động nạp vào ChromaDB.

Cách chạy:
  cd d:\thu_ky_cntt\backend
  .\venv\Scripts\python.exe crawl_ntu.py
  .\venv\Scripts\python.exe crawl_ntu.py --max-articles 8
  .\venv\Scripts\python.exe crawl_ntu.py --url https://khoacntt.ntu.edu.vn/thong-bao
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from app.rag.crawler import (
    DEFAULT_SEED_URL,
    crawl_khoa_cntt_notices_async,
    crawl_urls_async,
)
from app.rag.vectorstore import get_collection_stats

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Cào thông báo web Khoa CNTT (ĐH Nha Trang) bằng Crawl4AI -> ChromaDB"
    )
    parser.add_argument(
        "--seed-url",
        type=str,
        default=DEFAULT_SEED_URL,
        help=f"Trang gốc để tự tìm bài thông báo (mặc định: {DEFAULT_SEED_URL}).",
    )
    parser.add_argument(
        "--max-articles",
        type=int,
        default=5,
        help="Số lượng bài viết tối đa cào thêm từ trang gốc (mặc định: 5).",
    )
    parser.add_argument(
        "--url",
        action="append",
        dest="urls",
        help="Cào 1 hoặc nhiều URL cụ thể (có thể lặp lại cờ --url).",
    )
    parser.add_argument(
        "--no-ingest",
        action="store_true",
        help="Chỉ lưu file .md vào data_raw/web_notices/, chưa nạp vào ChromaDB.",
    )
    args = parser.parse_args()

    ingest = not args.no_ingest
    start = time.perf_counter()

    if args.urls:
        records = asyncio.run(crawl_urls_async(args.urls, ingest=ingest))
    else:
        records = asyncio.run(
            crawl_khoa_cntt_notices_async(
                seed_url=args.seed_url,
                max_articles=args.max_articles,
                ingest=ingest,
            )
        )

    elapsed = time.perf_counter() - start
    print(f"\n{'=' * 75}")
    print(f"HOÀN TẤT CÀO WEB SAU {elapsed:.2f}s — Đã lưu {len(records)} trang:")
    print(f"{'=' * 75}")
    for r in records:
        print(
            f"  - {r['file']} | {r['chars']} ký tự | {r['chunks']} chunks\n"
            f"    Tiêu đề: {r['title'] or '(Không có)'}\n"
            f"    URL    : {r['url']}"
        )
        for att in r.get("attachments", []):
            extra = f" — {att['note']}" if att.get("note") else ""
            print(
                f"      [Đính kèm] {att['file']} ({att['size_kb']} KB) -> "
                f"{att['chunks']} chunks{extra}"
            )

    if ingest:
        stats = get_collection_stats()
        print(
            f"\n[ChromaDB] Tổng cộng hiện có {stats['total_chunks']} chunks "
            f"từ {stats['total_files']} file."
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
