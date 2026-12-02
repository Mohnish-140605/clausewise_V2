from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    environment: Literal["development", "test", "production"] = "development"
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
    auth_secret_key: str = "clausewise-local-dev-secret"
    auth_session_ttl_hours: int = 24 * 7
    auth_otp_ttl_minutes: int = 10
    auth_expose_dev_otp: bool = True
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://127.0.0.1:8765/api/v1/auth/google/callback"
    frontend_app_url: str = "http://127.0.0.1:5173"
    auth_otp_resend_cooldown_seconds: int = Field(default=60, ge=1, le=3600)
    auth_otp_max_requests_per_hour: int = Field(default=5, ge=1, le=50)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_use_starttls: bool = True

    @model_validator(mode="after")
    def validate_production_auth(self):
        if self.environment == "production":
            if self.auth_expose_dev_otp:
                raise ValueError("AUTH_EXPOSE_DEV_OTP must be false in production.")
            if self.auth_secret_key == "clausewise-local-dev-secret" or len(self.auth_secret_key) < 32:
                raise ValueError("AUTH_SECRET_KEY must be a unique secret of at least 32 characters in production.")
            if not all((self.smtp_host, self.smtp_from_email)):
                raise ValueError("SMTP_HOST and SMTP_FROM_EMAIL are required in production for email OTP delivery.")
            if self.smtp_username and not self.smtp_password:
                raise ValueError("SMTP_PASSWORD is required when SMTP_USERNAME is set.")
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("Every production CORS origin must use HTTPS.")
            if not self.frontend_app_url.startswith("https://"):
                raise ValueError("FRONTEND_APP_URL must use HTTPS in production.")
            if self.google_client_id and self.google_client_secret:
                if not self.google_redirect_uri.startswith("https://"):
                    raise ValueError("GOOGLE_REDIRECT_URI must use HTTPS in production.")
        return self

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
