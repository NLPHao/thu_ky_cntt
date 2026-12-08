"""Quản lý Embedding cục bộ (bge-m3 qua Ollama) và VectorStore ChromaDB."""

from __future__ import annotations

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings

from app.config import settings

COLLECTION_NAME = "khoa_cntt_docs"


def get_embeddings() -> OllamaEmbeddings:
    """Khởi tạo model embedding bge-m3 chạy 100% local qua Ollama."""
    return OllamaEmbeddings(
        model=settings.ollama_embed_model,
        base_url=settings.ollama_base_url,
    )


def get_vectorstore() -> Chroma:
    """Mở (hoặc tạo mới) ChromaDB lưu cục bộ tại backend/chroma_db/."""
    chroma_dir = settings.resolved_chroma_db_dir
    chroma_dir.mkdir(parents=True, exist_ok=True)
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=get_embeddings(),
        persist_directory=str(chroma_dir),
    )


def search_documents(query: str, k: int = 6, expand_neighbors: bool = True) -> list[Document]:
    """
    Truy vấn top-k đoạn văn bản liên quan nhất trong ChromaDB.
    Khi expand_neighbors=True, tự động kéo thêm chunk liền kề (trước/sau) của 2 kết quả tốt nhất
    để tránh bị hụt nửa đầu hoặc nửa cuối của danh sách tiêu chí/quy định dài.
    """
    vectorstore = get_vectorstore()
    docs = vectorstore.similarity_search(query, k=k)
    if not expand_neighbors or not docs:
        return docs

    seen_keys: set[tuple[str, int]] = set()
    ordered_docs: list[Document] = []
    for doc in docs:
        src = str(doc.metadata.get("source_file", ""))
        idx = doc.metadata.get("chunk_index")
        if isinstance(idx, int):
            seen_keys.add((src, idx))
        ordered_docs.append(doc)

    # Mở rộng chunk liền kề cho top-2 kết quả khớp cao nhất
    neighbor_targets: list[tuple[str, int]] = []
    for doc in docs[:2]:
        src = str(doc.metadata.get("source_file", ""))
        idx = doc.metadata.get("chunk_index")
        if src and isinstance(idx, int):
            for n_idx in (idx - 1, idx + 1):
                if n_idx >= 0 and (src, n_idx) not in seen_keys:
                    seen_keys.add((src, n_idx))
                    neighbor_targets.append((src, n_idx))

    for src, n_idx in neighbor_targets:
        res = vectorstore.get(
            where={"$and": [{"source_file": src}, {"chunk_index": n_idx}]},
            include=["documents", "metadatas"],
        )
        texts = res.get("documents") or []
        metas = res.get("metadatas") or []
        for text, meta in zip(texts, metas):
            if text:
                ordered_docs.append(Document(page_content=text, metadata=meta or {}))

    return ordered_docs


def get_collection_stats() -> dict[str, int | list[str]]:
    """Trả về thống kê số chunk và danh sách file đã nạp trong ChromaDB."""
    vectorstore = get_vectorstore()
    data = vectorstore.get(include=["metadatas"])
    ids = data.get("ids") or []
    metadatas = data.get("metadatas") or []
    sources = sorted(
        {
            str(m.get("source_file", "unknown"))
            for m in metadatas
            if isinstance(m, dict) and m.get("source_file")
        }
    )
    return {
        "total_chunks": len(ids),
        "total_files": len(sources),
        "files": sources,
    }
