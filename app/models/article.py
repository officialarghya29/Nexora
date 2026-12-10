"""Article data contract: the standardized unit returned by every connector."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def ensure_utc(value: datetime | None) -> datetime | None:
    """Normalize any datetime to timezone-aware UTC (naive input is UTC)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize_body(text: str) -> str:
    """Normalize unicode/whitespace without destroying paragraphs or numbers."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\xa0", " ").replace("\u200b", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_WHITESPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    collapsed = "\n".join(lines)
    collapsed = _BLANK_LINES_RE.sub("\n\n", collapsed)
    return collapsed.strip()


def fingerprint_title(title: str) -> str:
    """Lowercase, strip punctuation and collapse whitespace for comparison."""
    text = unicodedata.normalize("NFKC", title).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def content_fingerprint(title: str, clean_text: str) -> str:
    """Deterministic fingerprint of normalized title + body."""
    normalized = f"{fingerprint_title(title)}\n{normalize_body(clean_text).lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def make_article_id(canonical_url: str) -> str:
    return hashlib.sha256(canonical_url.strip().encode("utf-8")).hexdigest()[:20]


def validate_http_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("URL must be a non-empty string")
    value = value.strip()
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"}:
        raise ValueError(f"URL must use http/https: {value}")
    if not parts.hostname:
        raise ValueError(f"URL must contain a host: {value}")
    return value


class Article(BaseModel):
    """One normalized news article collected from a source."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    id: str = Field(min_length=8)
    title: str = Field(min_length=1)
    url: str
    canonical_url: str
    published_at: datetime | None = None
    source_name: str = Field(min_length=1)
    clean_text: str = Field(min_length=1)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    content_hash: str = Field(min_length=8)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        cleaned = normalize_body(value)
        if not cleaned:
            raise ValueError("article title must not be empty")
        return cleaned

    @field_validator("url", "canonical_url")
    @classmethod
    def _valid_url(cls, value: str) -> str:
        return validate_http_url(value)

    @field_validator("published_at", "fetched_at")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value)

    @field_validator("clean_text")
    @classmethod
    def _body_not_blank(cls, value: str) -> str:
        cleaned = normalize_body(value)
        if not cleaned:
            raise ValueError("article clean_text must not be empty")
        return cleaned

    @classmethod
    def create(
        cls,
        *,
        title: str,
        url: str,
        source_name: str,
        clean_text: str,
        published_at: datetime | None = None,
        canonical_url: str | None = None,
        fetched_at: datetime | None = None,
    ) -> "Article":
        """Build an article with stable identifiers derived from its content."""
        if canonical_url is None:
            from app.processing.url_normalizer import canonicalize_url

            canonical_url = canonicalize_url(url)
        body = normalize_body(clean_text)
        title_clean = normalize_body(title)
        return cls(
            id=make_article_id(canonical_url),
            title=title_clean,
            url=url.strip(),
            canonical_url=canonical_url,
            published_at=published_at,
            source_name=source_name.strip(),
            clean_text=body,
            fetched_at=fetched_at or datetime.now(timezone.utc),
            content_hash=content_fingerprint(title_clean, body),
        )

    @property
    def domain(self) -> str:
        return (urlsplit(self.canonical_url).hostname or "").lower()
