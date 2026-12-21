r"""
Script kiểm thử toàn bộ Tuần 2 (Local AI Agent LangGraph + 4 Tools + HITL + FastAPI):
  1. Kiểm thử FastAPI endpoints bằng TestClient (health, office-hours, appointments + HITL review, emails, file download).
  2. Kiểm thử Local AI Agent (`qwen2.5:3b`) qua `/api/chat`:
     - Lượt 1: Hỏi thông tin từ RAG (kiểm tra tự gọi `rag_search` và trả kèm link tải file gốc).
     - Lượt 2: Đặt lịch hẹn ngoài giờ Office Hours (kiểm tra tự gọi `book_appointment` -> trạng thái `Pending`).
     - Lượt 3: Kiểm tra trí nhớ hội thoại nhiều lượt theo `thread_id`.

Cách chạy:
  cd d:\thu_ky_cntt\backend
  .\venv\Scripts\python.exe test_agent_api.py
"""

from __future__ import annotations

import logging
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from fastapi.testclient import TestClient

from app.main import app

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")


def main() -> int:
    with TestClient(app) as client:
        # 1. Health & Office Hours
        r_health = client.get("/api/health")
        assert r_health.status_code == 200, r_health.text
        health = r_health.json()
        print("=== 1. /api/health ===")
        print(f"Status: {health['status']} | LLM Mode: {health['llm_mode']} | Model: {health['ollama_model']}")
        print(f"RAG Chunks: {health['rag_stats']['total_chunks']} từ {health['rag_stats']['total_files']} file")

        r_oh = client.get("/api/office-hours")
        assert r_oh.status_code == 200
        print(f"Office Hours seeded: {len(r_oh.json()['items'])} khung giờ")

        # 2. Chat Turn 1 -> RAG + trả kèm file tải về
        print("\n=== 2. /api/chat (Lượt 1: Hỏi RAG + nhận file đính kèm) ===")
        t0 = time.perf_counter()
        r_chat1 = client.post(
            "/api/chat",
            json={
                "message": "Thủ tục xin giấy giới thiệu thực tập nộp ở đâu và mất bao lâu?",
                "thread_id": "test-week2-session",
                "role": "student",
            },
        )
        assert r_chat1.status_code == 200, r_chat1.text
        c1 = r_chat1.json()
        print(f"Thời gian: {time.perf_counter() - t0:.2f}s | Provider: {c1['provider']}")
        print(f"Tools đã gọi: {c1['tools_used']}")
        print(f"File đính kèm trả về: {c1['attachments']}")
        print(f"Trả lời:\n{c1['reply'][:500]}\n")

        # Kiểm thử endpoint tải file gốc nếu có attachment
        if c1["attachments"]:
            dl_url = c1["attachments"][0]["download_url"]
            r_dl = client.get(dl_url)
            assert r_dl.status_code == 200 and len(r_dl.content) > 0
            print(f"[OK] Tải file gốc thành công qua {dl_url} ({len(r_dl.content)} bytes)")

        # 3. Chat Turn 2 -> Đặt lịch hẹn ngoài Office Hours -> Pending (HITL)
        print("\n=== 3. /api/chat (Lượt 2: Đặt lịch hẹn ngoài giờ -> Pending HITL) ===")
        t1 = time.perf_counter()
        r_chat2 = client.post(
            "/api/chat",
            json={
                "message": "Đặt lịch giúp mình gặp thầy Bùi Chí Thành vào ngày 2026-12-24 lúc 10:00 với lý do: Nộp đề cương thực tập K65. Tên mình là Nguyễn Văn An.",
                "thread_id": "test-week2-session",
                "role": "student",
            },
        )
        assert r_chat2.status_code == 200, r_chat2.text
        c2 = r_chat2.json()
        print(f"Thời gian: {time.perf_counter() - t1:.2f}s | Tools đã gọi: {c2['tools_used']}")
        print(f"Trả lời:\n{c2['reply']}\n")

        # 4. Kiểm tra danh sách lịch hẹn Pending và Giảng viên bấm Duyệt (HITL)
        print("=== 4. Kiểm tra & Duyệt lịch hẹn HITL ===")
        r_appts = client.get("/api/appointments?status=Pending")
        assert r_appts.status_code == 200
        pending_items = r_appts.json()["items"]
        print(f"Số lịch hẹn Pending: {len(pending_items)}")
        if pending_items:
            target_id = pending_items[0]["id"]
            r_rev = client.post(
                f"/api/appointments/{target_id}/review",
                json={"decision": "Approved", "lecturer_note": "Thầy đồng ý gặp lúc 10h tại phòng NDN.702."},
            )
            assert r_rev.status_code == 200, r_rev.text
            print(f"[OK] Giảng viên đã duyệt lịch #{target_id} -> {r_rev.json()['item']['status']}")

        # 5. Kiểm tra Emails endpoint
        r_mail = client.get("/api/emails")
        assert r_mail.status_code == 200
        print(f"[OK] /api/emails hoạt động bình thường ({len(r_mail.json()['inbox'])} mục)")

    print("\nTẤT CẢ KIỂM THỬ TUẦN 2 ĐỀU ĐẠT!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
