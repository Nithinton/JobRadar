import logging

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "JobRadar API"
    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://jobradar:jobradar@localhost:5432/jobradar"
    embedding_dim: int = 768
    embedding_model: str = "BAAI/bge-base-en-v1.5"

    # Auth / JWT
    jwt_secret_key: str = "change-me-in-production-use-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Digest Emails (optional SMTP; logs dry-run if smtp_host or smtp_user/password is empty)
    frontend_url: str = "http://localhost:3000"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True

    # Digest Relevance & AI Verification (local Ollama)
    digest_recency_days: int = 14
    digest_min_similarity: float = 0.52
    digest_ai_filter_enabled: bool = True
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"

    # Worker telemetry key for background scraper/scheduler heartbeats
    worker_api_key: str = "jobradar-local-worker"

    # Comma-separated CORS origins (e.g. "http://localhost:3000,https://jobradar.vercel.app")
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @model_validator(mode="after")
    def _fallback_smtp_user(self) -> "Settings":
        if not self.smtp_user and self.smtp_from_email:
            self.smtp_user = self.smtp_from_email
        if not self.smtp_from_email and self.smtp_user:
            self.smtp_from_email = self.smtp_user
        if self.app_env.lower() == "production" and self.jwt_secret_key.startswith("change-me"):
            logger.warning("JWT_SECRET_KEY is using the default dev secret in production!")
        return self


settings = Settings()
