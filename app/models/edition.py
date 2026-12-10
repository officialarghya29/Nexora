"""Edition data contract shared by the Markdown and JSON outputs."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.extraction import CATEGORY_TITLES, Category, ExtractedStory
from app.models.verification import ClaimVerification, VerificationStatus


class RankingScore(BaseModel):
    total: float = Field(ge=0.0, le=1.0)
    breakdown: dict[str, float] = Field(default_factory=dict)
    explanation: str = Field(min_length=1)


class EditionStory(BaseModel):
    """A verified, ranked story ready for publication."""

    model_config = ConfigDict(str_strip_whitespace=True)

    story_id: str = Field(min_length=8)
    category: Category
    headline: str = Field(min_length=1)
    payload: ExtractedStory
    source_urls: list[str] = Field(min_length=1)
    source_names: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_review: bool = True
    review_reason: str | None = None
    ranking: RankingScore
    claims: list[ClaimVerification] = Field(default_factory=list)
    published_at: datetime | None = None

    @model_validator(mode="after")
    def _consistent_category(self) -> "EditionStory":
        if str(self.payload.category) != str(self.category):
            raise ValueError("edition story category must match its payload category")
        return self


class CategorySection(BaseModel):
    category: Category
    title: str
    stories: list[EditionStory] = Field(default_factory=list)


class SourceStats(BaseModel):
    source_name: str
    source_type: str = "unknown"
    status: str = "success"  # success | failed | empty
    items_fetched: int = 0
    items_parsed: int = 0
    items_rejected: int = 0
    error: str | None = None
    duration_seconds: float = 0.0


class GenerationStatistics(BaseModel):
    """Honest run statistics; unknown values stay explicitly unavailable."""

    items_fetched: int = 0
    items_parsed: int = 0
    items_rejected: int = 0
    duplicates_merged: int = 0
    unique_clusters: int = 0
    llm_requests: int = 0
    llm_failures: int = 0
    stories_extracted: int = 0
    stories_verified: int = 0
    stories_partially_verified: int = 0
    stories_unverified: int = 0
    stories_conflicting: int = 0
    stories_flagged_for_review: int = 0
    stories_filtered: int = 0
    items_published: int = 0
    duration_seconds: float = 0.0
    llm_tokens_input: int | None = None
    llm_tokens_output: int | None = None
    llm_tokens_total: int | None = None
    llm_cost_estimate: float | None = None
    llm_usage_available: bool = False
    retries: int = 0
    per_source: dict[str, SourceStats] = Field(default_factory=dict)
    stage_failures: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class Edition(BaseModel):
    """The single validated source for both edition.md and edition.json."""

    model_config = ConfigDict(str_strip_whitespace=True)

    edition_id: str = Field(min_length=8)
    title: str = Field(min_length=1)
    generated_at: datetime
    publication_date: date
    introduction: str
    closing: str
    sections: list[CategorySection] = Field(default_factory=list)
    total_stories: int = 0
    source_count: int = 0
    generation_statistics: GenerationStatistics = Field(default_factory=GenerationStatistics)

    @field_validator("generated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _totals_consistent(self) -> "Edition":
        object.__setattr__(self, "total_stories", sum(len(s.stories) for s in self.sections))
        return self

    @property
    def stories(self) -> list[EditionStory]:
        return [story for section in self.sections for story in section.stories]

    @classmethod
    def create(
        cls,
        *,
        title: str,
        introduction: str,
        closing: str,
        sections: list[CategorySection],
        statistics: GenerationStatistics,
        publication_date: date | None = None,
        generated_at: datetime | None = None,
        source_count: int | None = None,
    ) -> "Edition":
        now = generated_at or datetime.now(timezone.utc)
        by_category = {section.category: section.stories for section in sections}
        ordered = [
            CategorySection(
                category=category,
                title=CATEGORY_TITLES[category],
                stories=by_category.get(category, []),
            )
            for category in Category
        ]
        return cls(
            edition_id=uuid.uuid4().hex,
            title=title,
            generated_at=now,
            publication_date=publication_date or now.date(),
            introduction=introduction,
            closing=closing,
            sections=ordered,
            source_count=source_count if source_count is not None else 0,
            generation_statistics=statistics,
        )
