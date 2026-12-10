"""Connector interface and source configuration contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import Settings
from app.core.exceptions import ParseError
from app.core.logging import get_logger
from app.ingestion.http import HttpClient
from app.models.article import Article, validate_http_url
from app.processing.url_normalizer import canonicalize_url

logger = get_logger(__name__)

SourceType = Literal["rss", "atom", "html"]


class SourceConfig(BaseModel):
    """Configuration for one source, kept separate from connector logic."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1)
    type: SourceType
    url: str
    enabled: bool = True
    max_items: int = Field(default=25, ge=1, le=200)
    list_selector: str | None = None
    link_pattern: str | None = None
    title_selector: str | None = None
    content_selector: str | None = None
    date_selector: str | None = None
    fetch_full_text: bool = False

    @field_validator("url")
    @classmethod
    def _valid_url(cls, value: str) -> str:
        return validate_http_url(value)


@dataclass
class ConnectorResult:
    source_name: str
    source_type: str
    articles: list[Article] = field(default_factory=list)
    items_fetched: int = 0
    items_rejected: int = 0
    errors: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0


class BaseConnector(ABC):
    """Every connector returns standardized, validated Article records."""

    def __init__(self, config: SourceConfig, http: HttpClient, settings: Settings) -> None:
        self.config = config
        self.http = http
        self.settings = settings

    @property
    def max_items(self) -> int:
        """Apply the global per-source cap on top of the source-local limit."""
        return min(self.config.max_items, self.settings.max_articles_per_source)

    @abstractmethod
    async def fetch_raw(self) -> Any:
        """Fetch raw source material (feed text, HTML, ...)."""

    @abstractmethod
    def parse(self, raw: Any) -> list[Article]:
        """Parse raw source material into candidate articles."""

    def normalize(self, articles: list[Article]) -> list[Article]:
        normalized: list[Article] = []
        for article in articles:
            normalized.append(
                Article.create(
                    title=article.title,
                    url=article.url,
                    source_name=article.source_name or self.config.name,
                    clean_text=article.clean_text,
                    published_at=article.published_at,
                    fetched_at=article.fetched_at,
                )
            )
        return normalized

    def validate(self, articles: list[Article]) -> tuple[list[Article], int]:
        """Re-validate and drop unusable records, counting rejections."""
        valid: list[Article] = []
        rejected = 0
        for article in articles:
            try:
                checked = Article.model_validate(article.model_dump())
                if len(checked.clean_text) < self.settings.min_article_chars:
                    logger.info(
                        "article_rejected_short",
                        extra={"url": checked.url, "chars": len(checked.clean_text)},
                    )
                    rejected += 1
                    continue
                canonicalize_url(checked.url)
                valid.append(checked)
            except Exception as exc:  # noqa: BLE001 - malformed records must not crash ingestion
                logger.warning("article_rejected", extra={"error": str(exc)})
                rejected += 1
        return valid, rejected

    async def enrich(self, articles: list[Article]) -> list[Article]:
        """Optional hook to replace short feed summaries with full article text."""
        return articles

    async def fetch(self) -> ConnectorResult:
        """Full fetch -> parse -> enrich -> normalize -> validate cycle."""
        import time

        started = time.perf_counter()
        result = ConnectorResult(
            source_name=self.config.name,
            source_type=self.config.type,
        )
        try:
            raw = await self.fetch_raw()
        except Exception as exc:  # noqa: BLE001 - source isolation
            result.errors.append(str(exc))
            result.duration_seconds = time.perf_counter() - started
            logger.error("connector_fetch_failed", extra={"source": self.config.name, "error": str(exc)})
            return result

        try:
            parsed = self.parse(raw)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"parse failed: {exc}")
            result.duration_seconds = time.perf_counter() - started
            logger.error("connector_parse_failed", extra={"source": self.config.name, "error": str(exc)})
            return result

        result.items_fetched = len(parsed)
        try:
            parsed = await self.enrich(parsed)
        except Exception as exc:  # noqa: BLE001 - enrichment must never kill ingestion
            logger.warning(
                "connector_enrichment_failed",
                extra={"source": self.config.name, "error": str(exc)},
            )
        try:
            normalized = self.normalize(parsed)
            valid, rejected = self.validate(normalized)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"normalization failed: {exc}")
            result.duration_seconds = time.perf_counter() - started
            return result

        result.articles = valid
        result.items_rejected = rejected
        result.duration_seconds = time.perf_counter() - started
        logger.info(
            "connector_completed",
            extra={
                "source": self.config.name,
                "fetched": result.items_fetched,
                "valid": len(valid),
                "rejected": rejected,
                "duration_seconds": round(result.duration_seconds, 3),
            },
        )
        return result


def require_text(value: str | None, field_name: str) -> str:
    if value is None or not value.strip():
        raise ParseError(f"missing required field: {field_name}")
    return value.strip()
