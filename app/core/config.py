"""Central application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings. Every value can be overridden with an env var."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -----------------------------------------------------
    app_name: str = "Nexora"
    environment: str = "development"
    log_level: str = "INFO"
    output_dir: Path = BASE_DIR / "output"
    database_url: str = f"sqlite:///{BASE_DIR / 'nexora.db'}"
    sources_file: Path = BASE_DIR / "config" / "sources.json"

    # --- HTTP / ingestion -------------------------------------------------
    http_timeout_seconds: float = Field(default=20.0, gt=0)
    http_retries: int = Field(default=2, ge=0, le=5)
    http_backoff_base: float = Field(default=0.5, gt=0)
    http_user_agent: str = (
        "NexoraNewsBot/1.0 (+https://github.com/officialarghya29/Nexora)"
    )
    ingestion_concurrency: int = Field(default=5, ge=1, le=20)
    max_articles_per_source: int = Field(default=25, ge=1, le=200)
    min_article_chars: int = Field(default=200, ge=0)

    # --- LLM -------------------------------------------------------------
    llm_provider: str = "mock"  # "mock" | "openai"
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = Field(default=90.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_concurrency: int = Field(default=3, ge=1, le=10)
    llm_temperature: float = Field(default=0.0, ge=0, le=2)
    llm_max_input_chars: int = Field(default=12000, ge=500)
    # Optional pricing, used only for honest cost estimates when configured.
    llm_input_price_per_1k: float | None = None
    llm_output_price_per_1k: float | None = None

    # --- Processing / deduplication --------------------------------------
    title_similarity_threshold: float = Field(default=0.82, ge=0, le=1)
    text_similarity_threshold: float = Field(default=0.72, ge=0, le=1)

    # --- Editorial -------------------------------------------------------
    relevance_threshold: float = Field(default=0.30, ge=0, le=1)
    max_digest_stories: int = Field(default=25, ge=1, le=200)

    # --- Ranking weights (normalized at runtime) -------------------------
    weight_recency: float = Field(default=0.25, ge=0)
    weight_relevance: float = Field(default=0.25, ge=0)
    weight_signal: float = Field(default=0.25, ge=0)
    weight_corroboration: float = Field(default=0.15, ge=0)
    weight_completeness: float = Field(default=0.10, ge=0)

    @field_validator(
        "llm_api_key", "llm_input_price_per_1k", "llm_output_price_per_1k", mode="before"
    )
    @classmethod
    def _blank_optional(cls, value: object) -> object:
        """Treat empty env values as unset, as ``.env.example`` ships them blank."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("llm_provider")
    @classmethod
    def _validate_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"mock", "openai"}:
            raise ValueError("llm_provider must be 'mock' or 'openai'")
        return normalized

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"unsupported log level: {value}")
        return level

    @property
    def ranking_weights(self) -> dict[str, float]:
        """Return configured ranking weights, normalized to sum to 1."""
        raw = {
            "recency": self.weight_recency,
            "relevance": self.weight_relevance,
            "signal": self.weight_signal,
            "corroboration": self.weight_corroboration,
            "completeness": self.weight_completeness,
        }
        total = sum(raw.values())
        if total <= 0:
            raise ValueError("ranking weights must not all be zero")
        return {key: value / total for key, value in raw.items()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
