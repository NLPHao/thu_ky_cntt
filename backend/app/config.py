"""Cấu hình trung tâm cho Backend Thư ký ảo Khoa CNTT (ĐH Nha Trang)."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # LLM chính (Groq)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_timeout: int = 15

    # LLM dự phòng & Embedding cục bộ (Ollama)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "bge-m3"

    # Đường dẫn RAG
    data_raw_dir: str = "./data_raw"
    chroma_db_dir: str = "./chroma_db"

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def has_valid_groq_key(self) -> bool:
        key = self.groq_api_key.strip()
        return bool(key) and key != "your_groq_api_key_here"

    @property
    def resolved_data_raw_dir(self) -> Path:
        path = Path(self.data_raw_dir)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_chroma_db_dir(self) -> Path:
        path = Path(self.chroma_db_dir)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()


settings = Settings()
