"""FastAPI request/response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.edition import GenerationStatistics, RankingScore
from app.models.verification import ClaimVerification


class PublishedStoryResponse(BaseModel):
    story_id: str
    category: str
    headline: str
    summary: str
    details: dict[str, Any]
    source_urls: list[str]
    source_names: list[str]
    verification_status: str
    confidence: float
    needs_review: bool
    review_reason: str | None = None
    amount_unverified: bool = False
    ranking: dict[str, Any]
    claims: list[ClaimVerification] = Field(default_factory=list)
    published_at: datetime | None = None


class EditionDetailResponse(BaseModel):
    edition_id: str
    title: str
    generated_at: datetime
    publication_date: date
    introduction: str
    closing: str
    categories: dict[str, list[PublishedStoryResponse]]
    total_stories: int
    source_count: int
    generation_statistics: GenerationStatistics


class GenerationResponse(BaseModel):
    edition_id: str
    status: Literal["completed", "completed_empty"]
    generated_at: datetime
    items_fetched: int
    items_parsed: int
    duplicates_merged: int
    total_clusters: int
    stories_extracted: int
    stories_published: int
    stories_requiring_review: int
    duration_seconds: float
    statistics: GenerationStatistics
    markdown_path: str
    json_path: str
    warnings: list[str] = Field(default_factory=list)


class LatestEditionResponse(EditionDetailResponse):
    markdown: str


class HealthResponse(BaseModel):
    status: str
    app: str
    editions_stored: int


class ErrorResponse(BaseModel):
    detail: dict[str, Any]


class RankingResponse(BaseModel):
    score: float
    breakdown: dict[str, float]
    explanation: str
