"""Cấu hình trung tâm cho Backend Thư ký ảo Khoa CNTT (ĐH Nha Trang) — Kiến trúc Local-First AI."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # Chế độ chạy LLM:
    # - "local": 100% Local Ollama (MẶC ĐỊNH — bảo mật dữ liệu Khoa, chạy offline)
    # - "hybrid": Ưu tiên Local Ollama, chỉ fallback sang Groq nếu Ollama không khả dụng
    # - "cloud": Ưu tiên Groq Cloud (dùng để so sánh benchmark), lỗi tự fallback về Local Ollama
    llm_mode: str = "local"

    # LLM chính & Embedding cục bộ (100% Local Ollama)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "bge-m3"
    ollama_num_ctx: int = 8192

    # LLM Cloud tùy chọn / đối chứng (Groq)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_timeout: int = 15

    # Đường dẫn dữ liệu cục bộ & Chuỗi kết nối SQL (SQLAlchemy)
    # Mặc định chạy SQLite cục bộ; có thể đổi 1 dòng trong .env sang:
    #   PostgreSQL : postgresql+psycopg2://user:pass@localhost:5432/thu_ky_cntt
    #   MySQL      : mysql+pymysql://user:pass@localhost:3306/thu_ky_cntt
    #   SQL Server : mssql+pyodbc://user:pass@localhost/thu_ky_cntt?driver=ODBC+Driver+17+for+SQL+Server
    data_raw_dir: str = "./data_raw"
    chroma_db_dir: str = "./chroma_db"
    sqlite_db_path: str = "./app_data.db"
    database_url: str = ""

    # Email Tool (Google App Password - tùy chọn)
    email_address: str = ""
    email_app_password: str = ""
    # Mặc định False khi chạy thử nghiệm để email thông báo cho giảng viên chuyển về hộp thư hệ thống,
    # tránh gửi nhầm vào email công vụ @ntu.edu.vn thật của các thầy cô khi sinh viên đang test.
    allow_external_faculty_emails: bool = False

    # Tự động cào thông báo Khoa CNTT định kỳ (giờ, đặt 0 để tắt)
    auto_crawl_interval_hours: int = 12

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

    @property
    def resolved_sqlite_db_path(self) -> Path:
        path = Path(self.sqlite_db_path)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_database_url(self) -> str:
        raw = self.database_url.strip()
        if not raw:
            sqlite_path = self.resolved_sqlite_db_path
            sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{sqlite_path.as_posix()}"
        if raw.startswith("sqlite:///./"):
            rel = raw.removeprefix("sqlite:///./")
            abs_path = (BACKEND_DIR / rel).resolve()
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{abs_path.as_posix()}"
        return raw


settings = Settings()
