from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CodeViva"
    app_env: str = "development"
    debug: bool = True

    # Database: defaults to local SQLite; set postgresql+asyncpg://... for Postgres+pgvector
    database_url: str = "sqlite+aiosqlite:///./codeviva.db"

    # Async Worker: ARQ + Redis in prod, or in-process asyncio fallback locally
    redis_url: str = "redis://localhost:6379/0"
    use_redis_worker: bool = False

    # Ingestion Guardrails
    clone_base_dir: Path = Path("./tmp_repos")
    max_repo_size_mb: int = 50
    max_files_to_parse: int = 250
    clone_timeout_seconds: int = 45
    max_commits_to_analyze: int = 200

    # Viva & Voice Settings
    audio_cache_dir: Path = Path("./audio_cache")
    pass_threshold_practice: float = 60.0
    pass_threshold_strict: float = 70.0
    gemini_model: str = "gemini-3.5-flash"
    openai_model: str = "gpt-4o-mini"
    tts_voice: str = "en-US-AndrewNeural"

    # Production Security & Rate Limiting
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    rate_limit_enabled: bool = True
    rate_limit_ingest_per_hour: int = 12
    rate_limit_viva_per_hour: int = 60

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [o.strip() for o in self.allowed_origins.split(",") if o.strip()]
        return origins or ["*"]

    # Optional API Keys
    github_token: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    deepgram_api_key: str = ""

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


settings = Settings()
