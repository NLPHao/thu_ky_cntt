"""Quản lý Embedding cục bộ (bge-m3 qua Ollama) và VectorStore ChromaDB."""

from __future__ import annotations

import re

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings

from app.config import settings

COLLECTION_NAME = "khoa_cntt_docs"
DEFAULT_MAX_DISTANCE = 0.95
DEFAULT_RELATIVE_GAP = 0.14

_VI_STOPWORDS = {
    "là", "của", "và", "các", "có", "cho", "về", "tại", "ở", "trong", "được",
    "không", "những", "này", "đó", "khi", "thì", "như", "thế", "nào", "bao",
    "nhiêu", "lâu", "đâu", "gì", "một", "với", "từ", "đến", "cần", "phải",
    "hãy", "tôi", "mình", "bạn", "đang", "sẽ", "đã", "để", "hay", "hoặc",
}


def _extract_keywords(text: str) -> set[str]:
    tokens = re.findall(r"[^\W_]+", text.lower(), flags=re.UNICODE)
    return {t for t in tokens if len(t) >= 2 and t not in _VI_STOPWORDS}


def _hybrid_rerank_score(query_kw: set[str], doc: Document, l2_distance: float) -> float:
    """
    Hybrid Search nhẹ (100% Local, <1ms): kết hợp khoảng cách vector bge-m3 với độ khớp từ khóa tiếng Việt.
    Đoạn chứa đúng từ khóa nghiệp vụ (vd: 'giấy giới thiệu thực tập', 'cư trú', 'CTĐT K69')
    được ưu tiên lên đầu, đẩy tài liệu chỉ giống chung chung xuống dưới.
    """
    if not query_kw:
        return l2_distance
    haystack = f"{doc.metadata.get('source_file', '')} {doc.page_content}".lower()
    matched = sum(1 for kw in query_kw if kw in haystack)
    coverage = matched / len(query_kw)
    return l2_distance - (0.20 * coverage)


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


def search_documents_with_scores(
    query: str,
    k: int = 6,
    max_distance: float = DEFAULT_MAX_DISTANCE,
    relative_gap: float = DEFAULT_RELATIVE_GAP,
    expand_neighbors: bool = True,
) -> list[tuple[Document, float]]:
    """
    Truy vấn top-k đoạn văn bản liên quan nhất kèm khoảng cách L2 (nhỏ hơn = khớp hơn).
    - Lọc bỏ đoạn quá xa (score > max_distance) để tránh kéo tài liệu ngoài lề.
    - Lọc bỏ đoạn lệch quá nhiều so với kết quả tốt nhất (score > best_score + relative_gap).
    - Khi expand_neighbors=True, kéo thêm chunk liền trước/sau của top-2 kết quả khớp nhất.
    """
    vectorstore = get_vectorstore()
    raw_results = vectorstore.similarity_search_with_score(query, k=max(k * 2, 10))
    if not raw_results:
        return []

    # Bước 1: Chặn các câu hỏi hoàn toàn ngoài lề dựa trên khoảng cách vector gốc bge-m3
    min_raw_distance = min(score for _, score in raw_results)
    if min_raw_distance > max_distance:
        return []

    # Bước 2: Rerank Hybrid (Vector bge-m3 + khớp từ khóa tiếng Việt)
    query_kw = _extract_keywords(query)
    reranked = [
        (doc, _hybrid_rerank_score(query_kw, doc, float(score)))
        for doc, score in raw_results
        if float(score) <= max_distance
    ]
    reranked.sort(key=lambda item: item[1])
    if not reranked:
        return []

    best_score = reranked[0][1]
    cutoff = best_score + relative_gap
    filtered = [(doc, score) for doc, score in reranked[:k] if score <= cutoff]
    if not expand_neighbors or not filtered:
        return filtered

    seen_keys: set[tuple[str, int]] = set()
    ordered: list[tuple[Document, float]] = []
    for doc, score in filtered:
        src = str(doc.metadata.get("source_file", ""))
        idx = doc.metadata.get("chunk_index")
        if isinstance(idx, int):
            seen_keys.add((src, idx))
        ordered.append((doc, score))

    # Mở rộng chunk liền kề cho top-2 kết quả khớp cao nhất
    neighbor_targets: list[tuple[str, int, float]] = []
    for doc, score in filtered[:2]:
        src = str(doc.metadata.get("source_file", ""))
        idx = doc.metadata.get("chunk_index")
        if src and isinstance(idx, int):
            for n_idx in (idx - 1, idx + 1):
                if n_idx >= 0 and (src, n_idx) not in seen_keys:
                    seen_keys.add((src, n_idx))
                    neighbor_targets.append((src, n_idx, score + 0.01))

    for src, n_idx, est_score in neighbor_targets:
        res = vectorstore.get(
            where={"$and": [{"source_file": src}, {"chunk_index": n_idx}]},
            include=["documents", "metadatas"],
        )
        texts = res.get("documents") or []
        metas = res.get("metadatas") or []
        for text, meta in zip(texts, metas):
            if text:
                ordered.append((Document(page_content=text, metadata=meta or {}), est_score))

    return ordered


def search_documents(
    query: str,
    k: int = 6,
    expand_neighbors: bool = True,
    max_distance: float = DEFAULT_MAX_DISTANCE,
) -> list[Document]:
    """Wrapper trả về danh sách Document đã lọc ngưỡng tương đồng."""
    pairs = search_documents_with_scores(
        query=query,
        k=k,
        max_distance=max_distance,
        expand_neighbors=expand_neighbors,
    )
    return [doc for doc, _ in pairs]


def get_collection_stats() -> dict[str, int | list[str]]:
    """Trả về thống kê số chunk và danh sách file đã nạp trong ChromaDB."""
    counts = get_file_chunk_counts()
    sources = sorted(counts.keys())
    return {
        "total_chunks": sum(counts.values()),
        "total_files": len(sources),
        "files": sources,
    }


def get_file_chunk_counts() -> dict[str, int]:
    """Đếm số chunk theo từng source_file đang có trong ChromaDB."""
    vectorstore = get_vectorstore()
    data = vectorstore.get(include=["metadatas"])
    metadatas = data.get("metadatas") or []
    counts: dict[str, int] = {}
    for m in metadatas:
        if isinstance(m, dict) and m.get("source_file"):
            src = str(m["source_file"])
            counts[src] = counts.get(src, 0) + 1
    return counts


def delete_document_by_source_file(filename: str) -> int:
    """Xóa toàn bộ chunk thuộc một file cụ thể khỏi ChromaDB."""
    vectorstore = get_vectorstore()
    existing = vectorstore.get(where={"source_file": filename})
    ids = existing.get("ids") or []
    if ids:
        vectorstore.delete(ids=ids)
    return len(ids)
