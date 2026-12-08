"""RAG pipeline module (ChromaDB + Ollama bge-m3 + Hybrid LLM)."""

from app.rag.crawler import crawl_khoa_cntt_notices
from app.rag.ingest import ingest_directory, ingest_file
from app.rag.qa import ask_rag
from app.rag.vectorstore import get_collection_stats, get_vectorstore, search_documents

__all__ = [
    "ask_rag",
    "crawl_khoa_cntt_notices",
    "get_collection_stats",
    "get_vectorstore",
    "ingest_directory",
    "ingest_file",
    "search_documents",
]
