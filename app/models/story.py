"""Story cluster data contract: articles describing one underlying news event."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.article import Article

MergeMethod = Literal[
    "canonical_url", "content_hash", "title_similarity", "text_similarity", "event_signature"
]


def _first_sentences(text: str, limit: int = 3, max_chars: int = 700) -> str:
    compact = re.sub(r"\s+", " ", text or "").strip()
    if not compact:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", compact)
    excerpt = " ".join(sentences[:limit]).strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[: max_chars - 1].rsplit(" ", 1)[0] + "…"
    return excerpt


class MergeEvidence(BaseModel):
    """Explainable record of why two or more articles were merged."""

    method: MergeMethod
    article_ids: list[str] = Field(min_length=1)
    similarity: float | None = Field(default=None, ge=0, le=1)
    explanation: str = Field(min_length=1)


class StoryCluster(BaseModel):
    """A set of articles covering the same event, preserving every source."""

    model_config = ConfigDict(str_strip_whitespace=True)

    cluster_id: str = Field(min_length=8)
    primary_title: str = Field(min_length=1)
    articles: list[Article] = Field(min_length=1)
    source_urls: list[str] = Field(min_length=1)
    merged_summary: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    merge_evidence: list[MergeEvidence] = Field(default_factory=list)

    @field_validator("created_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _unique_source_urls(self) -> "StoryCluster":
        seen: list[str] = []
        for url in self.source_urls:
            if url not in seen:
                seen.append(url)
        object.__setattr__(self, "source_urls", seen)
        return self

    @property
    def primary_article(self) -> Article:
        """The article with the most content is used as the representative."""
        return max(self.articles, key=lambda article: len(article.clean_text))

    @property
    def source_names(self) -> list[str]:
        names: list[str] = []
        for article in self.articles:
            if article.source_name not in names:
                names.append(article.source_name)
        return names

    @property
    def published_at(self) -> datetime | None:
        dates = [article.published_at for article in self.articles if article.published_at]
        return max(dates) if dates else None

    @classmethod
    def create(
        cls,
        articles: list[Article],
        merge_evidence: list[MergeEvidence] | None = None,
        created_at: datetime | None = None,
    ) -> "StoryCluster":
        if not articles:
            raise ValueError("a story cluster requires at least one article")
        ordered = sorted(
            articles,
            key=lambda article: (
                len(article.clean_text),
                article.published_at or datetime.min.replace(tzinfo=timezone.utc),
            ),
            reverse=True,
        )
        primary = ordered[0]
        cluster_key = "|".join(sorted({article.canonical_url for article in ordered}))
        cluster_id = hashlib.sha256(cluster_key.encode("utf-8")).hexdigest()[:20]
        sources = list(dict.fromkeys(article.url for article in ordered))
        summary = _first_sentences(primary.clean_text)
        if len(ordered) > 1:
            summary = (
                f"{summary} This event is covered by {len(ordered)} articles "
                f"from {len({a.source_name for a in ordered})} source(s)."
            )
        return cls(
            cluster_id=cluster_id,
            primary_title=primary.title,
            articles=ordered,
            source_urls=sources,
            merged_summary=summary,
            created_at=created_at or datetime.now(timezone.utc),
            merge_evidence=merge_evidence or [],
        )
