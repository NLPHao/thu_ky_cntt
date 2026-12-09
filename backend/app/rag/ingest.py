"""Pipeline đọc tài liệu (.pdf có tự động OCR cho bản scan, .docx, .txt, .md),
cắt chunk và nạp vào ChromaDB.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

from docx import Document as DocxDocument
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.config import BACKEND_DIR, settings
from app.rag.vectorstore import get_vectorstore

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
TESSDATA_DIR = BACKEND_DIR / "tessdata"
MIN_TEXT_LEN_BEFORE_OCR = 30


def _find_tesseract_exe() -> str | None:
    """Tự tìm file tesseract.exe trong PATH hoặc các thư mục cài đặt phổ biến trên Windows."""
    in_path = shutil.which("tesseract")
    if in_path:
        return in_path

    candidates = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return None


def _ocr_pdf_pages(file_path: Path, page_indices: list[int], dpi: int = 250) -> dict[int, str]:
    """
    Chạy OCR tiếng Việt (Tesseract vie+eng) trên các trang PDF dạng ảnh scan.
    page_indices: danh sách chỉ số trang 0-based cần OCR.
    """
    if not page_indices:
        return {}

    tesseract_exe = _find_tesseract_exe()
    if not tesseract_exe:
        logger.warning(
            "Không tìm thấy tesseract.exe nên không thể OCR file PDF scan '%s'.",
            file_path.name,
        )
        return {}

    try:
        import pymupdf
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        logger.warning("Thiếu thư viện OCR (pymupdf/pytesseract/Pillow): %s", exc)
        return {}

    pytesseract.pytesseract.tesseract_cmd = tesseract_exe
    tess_config = "--psm 6"
    lang = "vie+eng"
    if (TESSDATA_DIR / "vie.traineddata").exists():
        os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)
    else:
        lang = "eng"
        logger.warning("Chưa thấy vie.traineddata tại %s, tạm dùng lang='eng'.", TESSDATA_DIR)

    logger.info(
        "Phát hiện %d trang PDF scan trong '%s' -> Đang chạy OCR tiếng Việt (Tesseract)...",
        len(page_indices),
        file_path.name,
    )

    ocr_results: dict[int, str] = {}
    with pymupdf.open(str(file_path)) as pdf_doc:
        for idx in page_indices:
            if idx >= len(pdf_doc):
                continue
            page = pdf_doc[idx]
            pix = page.get_pixmap(dpi=dpi)
            mode = "RGB" if pix.n < 4 else "RGBA"
            img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
            if mode == "RGBA":
                img = img.convert("RGB")

            text = pytesseract.image_to_string(img, lang=lang, config=tess_config).strip()
            if text:
                ocr_results[idx] = text

    logger.info(
        "OCR hoàn tất '%s': trích xuất được văn bản từ %d/%d trang scan.",
        file_path.name,
        len(ocr_results),
        len(page_indices),
    )
    return ocr_results


def _load_pdf(file_path: Path) -> list[Document]:
    """
    Đọc từng trang PDF bằng pypdf; tự động bật OCR cho các trang scan dạng ảnh.
    Gộp liền mạch các trang (có gắn nhãn [Trang X]) để không cắt đứt ngang danh sách điều kiện giữa 2 trang.
    """
    reader = PdfReader(str(file_path))
    extracted_by_page: dict[int, str] = {}
    scan_page_indices: list[int] = []

    for idx, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if len(text) >= MIN_TEXT_LEN_BEFORE_OCR:
            extracted_by_page[idx] = text
        else:
            scan_page_indices.append(idx)

    ocr_by_page = _ocr_pdf_pages(file_path, scan_page_indices) if scan_page_indices else {}

    page_blocks: list[str] = []
    any_ocr = False
    for idx in range(len(reader.pages)):
        if idx in extracted_by_page:
            text = extracted_by_page[idx]
        elif idx in ocr_by_page:
            text = ocr_by_page[idx]
            any_ocr = True
        else:
            continue
        page_blocks.append(f"[Trang {idx + 1}]\n{text}")

    if not page_blocks:
        return []

    return [
        Document(
            page_content="\n\n".join(page_blocks),
            metadata={
                "source_file": file_path.name,
                "file_type": "pdf",
                "total_pages": len(reader.pages),
                "ocr": any_ocr,
            },
        )
    ]


def _load_docx(file_path: Path) -> list[Document]:
    """Đọc toàn bộ đoạn văn và bảng biểu trong file Word (.docx)."""
    doc = DocxDocument(str(file_path))
    parts: list[str] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            parts.append(text)

    for table in doc.tables:
        rows_text: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                rows_text.append(" | ".join(cells))
        if rows_text:
            parts.append("\n".join(rows_text))

    full_text = "\n\n".join(parts).strip()
    if not full_text:
        return []

    return [
        Document(
            page_content=full_text,
            metadata={
                "source_file": file_path.name,
                "file_type": "docx",
            },
        )
    ]


def _load_text(file_path: Path) -> list[Document]:
    """Đọc file văn bản thuần (.txt, .md)."""
    text = file_path.read_text(encoding="utf-8", errors="ignore").strip()
    if not text:
        return []
    return [
        Document(
            page_content=text,
            metadata={
                "source_file": file_path.name,
                "file_type": file_path.suffix.lstrip(".").lower(),
            },
        )
    ]


def load_file(file_path: Path) -> list[Document]:
    """Tự động chọn loader phù hợp theo phần mở rộng file."""
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        return _load_pdf(file_path)
    if ext == ".docx":
        return _load_docx(file_path)
    if ext in {".txt", ".md"}:
        return _load_text(file_path)
    raise ValueError(f"Định dạng không hỗ trợ: {ext}")


def split_documents(
    documents: list[Document],
    chunk_size: int = 1500,
    chunk_overlap: int = 300,
) -> list[Document]:
    """Cắt tài liệu thành các đoạn đủ lớn (1500 ký tự, overlap 300) để giữ trọn mục điều kiện/quy chế."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", "; ", " ", ""],
    )
    chunks = splitter.split_documents(documents)
    for idx, chunk in enumerate(chunks):
        chunk.metadata["chunk_index"] = idx
    return chunks


def ingest_file(
    file_path: Path,
    source_type: str | None = None,
    uploaded_by: str = "Hệ thống",
) -> int:
    """
    Nạp (hoặc cập nhật) 1 file vào ChromaDB và ghi siêu dữ liệu vào bảng SQL rag_documents.
    Tự động xóa các chunk cũ của cùng file để tránh trùng lặp dữ liệu.

    Returns:
        Số chunk đã nạp vào ChromaDB.
    """
    file_path = Path(file_path).resolve()
    if not file_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {file_path}")

    raw_docs = load_file(file_path)
    if not raw_docs:
        logger.warning("File rỗng hoặc không trích xuất được văn bản: %s", file_path.name)
        return 0

    used_ocr = any(bool(d.metadata.get("ocr")) for d in raw_docs)
    chunks = split_documents(raw_docs)
    vectorstore = get_vectorstore()

    # Xóa bản cũ của cùng file (nếu có) trước khi nạp lại
    existing = vectorstore.get(where={"source_file": file_path.name})
    existing_ids = existing.get("ids") or []
    if existing_ids:
        vectorstore.delete(ids=existing_ids)
        logger.info("Đã xóa %d chunk cũ của '%s' để cập nhật.", len(existing_ids), file_path.name)

    vectorstore.add_documents(chunks)
    logger.info("Đã nạp %d chunk từ '%s' vào ChromaDB.", len(chunks), file_path.name)

    # Ghi nhận siêu dữ liệu vào bảng SQL rag_documents
    try:
        from app.db import init_db, upsert_rag_document

        init_db()
        path_str = str(file_path)
        detected_source = source_type
        if not detected_source:
            if "web_notices" in path_str:
                detected_source = "web_crawl"
            elif "web_attachments" in path_str:
                detected_source = "web_attachment"
            elif "uploaded" in path_str:
                detected_source = "upload"
            else:
                detected_source = "local_file"

        upsert_rag_document(
            filename=file_path.name,
            file_path=path_str,
            file_type=file_path.suffix.lstrip(".").lower(),
            chunk_count=len(chunks),
            size_kb=file_path.stat().st_size / 1024,
            source_type=detected_source,
            uploaded_by=uploaded_by,
            used_ocr=used_ocr,
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Không ghi được metadata rag_documents: %s", exc)

    return len(chunks)


def ingest_directory(data_dir: Path | None = None) -> dict[str, int]:
    """Quét và nạp toàn bộ file hợp lệ trong thư mục data_raw vào ChromaDB."""
    target_dir = Path(data_dir).resolve() if data_dir else settings.resolved_data_raw_dir
    if not target_dir.exists():
        raise FileNotFoundError(f"Không tìm thấy thư mục dữ liệu: {target_dir}")

    results: dict[str, int] = {}
    files = sorted(
        p
        for p in target_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )

    if not files:
        logger.warning("Không có file %s nào trong %s.", sorted(SUPPORTED_EXTENSIONS), target_dir)
        return results

    for file_path in files:
        try:
            count = ingest_file(file_path)
            results[file_path.name] = count
        except Exception as exc:  # noqa: BLE001
            logger.error("Lỗi khi nạp '%s': %s", file_path.name, exc)
            results[file_path.name] = 0

    return results
