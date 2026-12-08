"""Module hỏi đáp RAG: kết hợp ChromaDB (bge-m3) với LLM Hybrid Fallback."""

from __future__ import annotations

from langchain_core.documents import Document

from app.llm import invoke_with_fallback
from app.rag.vectorstore import search_documents

RAG_SYSTEM_PROMPT = """Bạn là Thư ký ảo chính thức của Khoa Công nghệ Thông tin - Trường Đại học Nha Trang.
Nguyên tắc trả lời bắt buộc:
1. Chỉ trả lời dựa trên thông tin có trong phần [TÀI LIỆU THAM KHẢO] được cung cấp bên dưới.
2. Trả lời bằng tiếng Việt rõ ràng, lịch sự, có cấu trúc gạch đầu dòng dễ đọc.
3. Khi người dùng hỏi về tiêu chí, điều kiện, quy định, quy trình hoặc hồ sơ: PHẢI liệt kê ĐẦY ĐỦ tất cả các mục/điều kiện có trong tài liệu (không tóm tắt quá mức làm rơi mất các điều kiện quan trọng như quốc tịch, nơi cư trú, độ tuổi, bằng cấp, điểm số, ngoại ngữ, tin học, chứng chỉ nghiệp vụ, hoặc các trường hợp không được dự tuyển).
4. Khi người dùng đưa ra một tình huống cá nhân (ví dụ: đang định cư ở nước ngoài, chưa đủ tuổi, học ngành gần...), hãy đối chiếu trực tiếp với từng điều kiện liên quan trong tài liệu và kết luận rõ ràng (KHÔNG nói "chưa có thông tin" nếu tài liệu đã có điều kiện liên quan để suy luận và kết luận).
5. Nếu trong tài liệu OCR có vài lỗi dấu chính tả nhỏ (ví dụ "Dang cư trú" -> "Đang cư trú", "Mắt năng lực" -> "Mất năng lực"), hãy diễn đạt lại đúng chính tả tiếng Việt nhưng tuyệt đối giữ nguyên ý gốc.
6. Cuối câu trả lời, ghi rõ tên nguồn tài liệu đã tham khảo.
7. CHỈ khi [TÀI LIỆU THAM KHẢO] hoàn toàn không liên quan gì đến câu hỏi thì mới trả lời: "Hiện tại tài liệu của Khoa chưa có thông tin về vấn đề này." — tuyệt đối KHÔNG tự bịa thông tin."""


def format_context(docs: list[Document]) -> str:
    """Định dạng các chunk truy xuất được thành ngữ cảnh cho LLM."""
    blocks: list[str] = []
    for i, doc in enumerate(docs, start=1):
        source = doc.metadata.get("source_file", "Không rõ nguồn")
        page = doc.metadata.get("page")
        page_label = f" (Trang {page})" if page else ""
        blocks.append(f"[Đoạn {i} - {source}{page_label}]\n{doc.page_content}")
    return "\n\n---\n\n".join(blocks)


def ask_rag(
    question: str,
    k: int = 6,
    force_local: bool = False,
) -> tuple[str, str, list[Document]]:
    """
    Thực hiện hỏi đáp RAG hoàn chỉnh.

    Returns:
        tuple[answer, provider_used, retrieved_docs]
    """
    docs = search_documents(question, k=k)
    if not docs:
        return (
            "Hiện tại kho tri thức (ChromaDB) chưa có tài liệu nào. "
            "Vui lòng nạp tài liệu vào backend/data_raw/ trước khi hỏi đáp.",
            "No-LLM (Empty DB)",
            [],
        )

    context = format_context(docs)
    user_prompt = (
        f"[TÀI LIỆU THAM KHẢO]\n{context}\n\n"
        f"[CÂU HỎI CỦA NGƯỜI DÙNG]\n{question}"
    )

    answer, provider = invoke_with_fallback(
        prompt=user_prompt,
        system_prompt=RAG_SYSTEM_PROMPT,
        temperature=0.1,
        force_local=force_local,
    )
    return answer, provider, docs
