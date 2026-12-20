from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REDLINE_", env_file=".env", extra="ignore")

    # Database: Postgres + pgvector in production; SQLite works for local dev and tests.
    database_url: str = f"sqlite:///{BACKEND_DIR / 'redline.db'}"
    storage_dir: Path = BACKEND_DIR / "storage"

    # Auth
    jwt_secret: str = "dev-only-insecure-secret-change-me-in-production"
    jwt_ttl_hours: int = 72
    cookie_secure: bool = False

    # Analysis
    default_model: str = "heuristic"  # e.g. "anthropic:claude-opus-5-5", "openai:gpt-5-mini"
    allowed_models: str = "heuristic,anthropic:claude-opus-5-5,anthropic:claude-haiku-5-5,openai:gpt-5-mini"
    embedder: str = "hashing"  # "hashing" (offline, deterministic) or "openai:text-embedding-3-small"
    embedding_dim: int = 256
    llm_batch_size: int = 12
    llm_max_retries: int = 2
    llm_concurrency: int = 4
    max_pages: int = 200
    max_upload_mb: int = 25

    # Jobs: run analysis in an in-process thread (dev) or leave it to `python -m redline.worker`.
    inline_jobs: bool = True

    # Billing via Meterline (usage-based billing service). Events are written to an outbox
    # table and flushed by the worker; if no URL is configured they stay in the outbox.
    meterline_url: str | None = None
    meterline_api_key: str | None = None

    cors_origins: str = "http://localhost:3000"

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def allowed_model_list(self) -> list[str]:
        return [m.strip() for m in self.allowed_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
