"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULTS = {
    "change-me-generate-with-openssl-rand-hex-32",
    "dev-insecure-secret-key",
    "",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "ShopAssist Live"
    app_env: str = "demo"
    app_origin: str = "http://localhost:8000"
    host: str = "0.0.0.0"
    port: int = 8000

    database_url: str = (
        "postgresql+asyncpg://shopassist:shopassist@localhost:5432/shopassist"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_timeout: int = 10
    db_pool_recycle: int = 1800
    db_statement_timeout_ms: int = 15000

    jwt_secret: str = "dev-insecure-secret-key"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60
    session_cookie_name: str = "sa_session"
    csrf_cookie_name: str = "sa_csrf"
    cookie_secure: bool = False

    demo_otp_enabled: bool = True
    demo_otp_code: str = "123456"
    otp_ttl_minutes: int = 5
    otp_max_attempts: int = 5
    ws_ticket_ttl_seconds: int = 60

    openai_enabled: bool = False
    openai_api_key: str = ""
    openai_model: str = "gpt-5.4-mini-2026-03-17"
    openai_timeout_seconds: float = 8.0

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_backend: str = "auto"  # auto | sentence | hash
    embedding_batch_size: int = 32
    rag_chunk_words: int = 350
    rag_chunk_overlap: int = 50
    rag_top_k: int = 4
    rag_relevance_threshold: float = 0.30
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 10

    delivery_webhook_secret: str = "dev-webhook-secret"
    delivery_webhook_tolerance_seconds: int = 300

    return_window_days: int = 7
    refund_estimate_business_days: int = 7
    active_chat_window_minutes: int = 30

    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    redis_url: str = ""
    outbox_poll_seconds: float = 0.5
    outbox_max_attempts: int = 8
    cleanup_interval_seconds: float = 300.0

    log_level: str = "INFO"
    max_chat_message_chars: int = 2000
    frontend_dir: str = ""
    policies_dir: str = ""

    # Test/ops helpers
    local_data_dir: str = "./data"
    testing: bool = False

    @field_validator("app_env")
    @classmethod
    def _valid_env(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"demo", "test", "production"}:
            raise ValueError("APP_ENV must be demo, test or production")
        return value

    @field_validator("embedding_backend")
    @classmethod
    def _valid_embedding_backend(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"auto", "sentence", "hash"}:
            raise ValueError("EMBEDDING_BACKEND must be auto, sentence or hash")
        return value

    @property
    def is_demo(self) -> bool:
        return self.app_env == "demo"

    @property
    def is_test(self) -> bool:
        return self.app_env == "test" or self.testing

    @property
    def allowed_origins(self) -> list[str]:
        origins = {o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()}
        origins.add(self.app_origin.rstrip("/"))
        return sorted(origins)

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[3]

    @property
    def frontend_path(self) -> Path:
        return Path(self.frontend_dir) if self.frontend_dir else self.repo_root / "frontend"

    @property
    def policies_path(self) -> Path:
        return Path(self.policies_dir) if self.policies_dir else self.repo_root / "policies"

    @property
    def upload_path(self) -> Path:
        return Path(self.upload_dir)

    def ensure_runtime_dirs(self) -> None:
        self.upload_path.mkdir(parents=True, exist_ok=True)

    def validate_for_runtime(self) -> None:
        """Refuse insecure defaults outside the local demo."""
        if self.app_env == "production":
            if self.jwt_secret in INSECURE_DEFAULTS or len(self.jwt_secret) < 32:
                raise RuntimeError(
                    "JWT_SECRET must be a strong, unique secret in production"
                )
            if self.delivery_webhook_secret in {"dev-webhook-secret", ""}:
                raise RuntimeError(
                    "DELIVERY_WEBHOOK_SECRET must be configured in production"
                )
            if self.demo_otp_enabled:
                raise RuntimeError(
                    "DEMO_OTP_ENABLED must be false in production "
                    "(mock OTP is forbidden outside demo mode)"
                )
            if not self.cookie_secure:
                raise RuntimeError("COOKIE_SECURE must be true in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
