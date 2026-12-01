from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "ClauseWise API"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./clausewise.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    log_level: str = "INFO"
    tender_llm_provider: Literal["rule_based", "ollama"] = "rule_based"
    ollama_url: str = "http://127.0.0.1:11434/api/chat"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: float = Field(default=120, gt=0)
    tender_document_storage_dir: Path = BACKEND_DIR / "var" / "tender_documents"
    company_document_storage_dir: Path = BACKEND_DIR / "var" / "company_documents"
    workflow_checkpoint_db_path: Path = BACKEND_DIR / "var" / "workflow_checkpoints.sqlite"
    tender_upload_max_bytes: int = 25 * 1024 * 1024
    tender_pdf_max_pages: int = 500

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
