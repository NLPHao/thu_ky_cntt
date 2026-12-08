# ĐỀ TÀI: XÂY DỰNG THƯ KÝ ẢO CHO KHOA CNTT (ĐH NHA TRANG) DỰA TRÊN LLM VÀ AI AGENT

## 1. Thông tin chung & Ràng buộc thực tế
- **GVHD:** Nguyễn Đình Hưng (Đề tài số 3 - Thực tập chuyên ngành K65).
- **Thời gian thực hiện:** 4 tuần (6 tiếng/ngày) -> **Yêu cầu code gọn nhẹ, thực dụng, không over-engineer.**
- **Cấu hình máy chạy dự án:** Windows, i5 Gen 12, 32GB RAM, NVIDIA RTX (4GB VRAM), lưu trữ toàn bộ dự án và model ở ổ `D:` (`D:\thuky_ao_cntt`, `OLLAMA_MODELS=D:\ollama_models`).
- **Yêu cầu đề tài:** 
Tìm hiểu mô hình ngôn ngữ lớn (LLM) nguồn
mở và lập trình AI agent.
Xây dựng thư ký ảo cho Khoa CNTT có khả năng
tự thực hiện một số tác vụ: hỏi đáp thông tin, đặt
lịch hẹn, trả lời email…


## 2. Kiến trúc & Tech Stack bắt buộc (Định hướng Local-First AI)
- **LLM (Ưu tiên 100% Local AI — Local-First):**
  - **Chính (Mặc định):** Local **Ollama** chạy hoàn toàn trên máy với **`qwen2.5:3b`** (đã đo kiểm thực nghiệm: chiếm `2.3 GB` — chạy `100% GPU` trên RTX 4GB VRAM, gọi Tool chỉ `1.19s`, bảo mật dữ liệu nội bộ Khoa, hoạt động offline 100%).
  - **Tùy chọn đối chứng / Mở rộng (Cloud):** Groq API (`langchain-groq`) chỉ dùng khi chủ động bật chế độ Cloud hoặc để so sánh thực nghiệm (benchmark) tốc độ & chất lượng với Local AI trong báo cáo.
- **RAG (Tri thức Khoa CNTT - 100% Local):**
  - Embedding: `bge-m3` qua Ollama (tối ưu tiếng Việt).
  - Vector DB: **ChromaDB** lưu cục bộ tại `backend/chroma_db/`.
  - Nguồn dữ liệu: File `.pdf`, `.docx` trong `backend/data_raw/` + cào thông báo web Khoa bằng `Crawl4AI`.
- **AI Agent Framework:** **LangGraph** (Python) hỗ trợ điều phối Tool Calling và cơ chế **Human-in-the-Loop (HITL)**.
- **Tools cốt lõi của Agent:**
  1. `rag_search`: Tra cứu quy chế, biểu mẫu, thông tin Khoa CNTT từ ChromaDB (kèm trả về link tải file gốc `.pdf`/`.docx` liên quan trong `data_raw/` để hiển thị nút tải trực tiếp trên khung chat).
  2. `web_search`: Tìm kiếm tin tức mới trên `ntu.edu.vn` (dùng DuckDuckGo hoặc Tavily).
  3. `appointment_tool`: Kiểm tra lịch trống và đặt lịch hẹn (lưu SQLite + đồng bộ Google Calendar). Bắt buộc có trạng thái `Pending` để Giảng viên duyệt (HITL), trừ khung giờ `Office Hours` cố định thì tự động duyệt.
  4. `email_tool`: Đọc, tóm tắt và soạn/gửi email qua Python `smtplib` / `imaplib` (dùng Google App Password cho gọn, không cần OAuth2 phức tạp).
- **Backend:** FastAPI (`D:\thuky_ao_cntt\backend`).
- **Frontend:** Next.js + TypeScript + shadcn/ui (`D:\thuky_ao_cntt\frontend`).
  - Giản lược xác thực: Dùng 2 tài khoản mẫu chuyển đổi nhanh (**Sinh viên** và **Giảng viên**) để tập trung vào lõi AI Agent.
  - 3 màn hình chính: Khung Chat (có hiển thị trạng thái gọi tool), Tab Quản lý/Duyệt lịch hẹn & Email, Tab Upload tài liệu RAG.

## 3. Lộ trình triển khai cuốn chiếu (4 tuần)
- **Tuần 1:** Dựng khung dự án, cài đặt môi trường ảo (`venv`), cấu hình LLM Fallback (Groq -> Ollama), xây dựng pipeline nạp dữ liệu RAG vào ChromaDB và test hỏi đáp.
- **Tuần 2:** Xây dựng AI Agent bằng LangGraph với các Tools (RAG, Lịch hẹn + HITL, Email) và đóng gói API bằng FastAPI.
- **Tuần 3:** Xây dựng giao diện Next.js, kết nối FastAPI và kiểm thử các kịch bản thực tế.
- **Tuần 4:** Hoàn thiện, tối ưu, quay video demo và viết báo cáo.