"""Category-specific structured extraction contracts.

The LLM is force-shaped into one of four categories. Nullable fields encode
"not stated in the source" and must never be filled by invention.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.article import validate_http_url
from app.models.verification import VerificationStatus


class Category(StrEnum):
    FUNDRAISING = "fundraising"
    TALENT_LEADERSHIP = "talent_leadership"
    STARTUPS_HIRING = "startups_hiring"
    COMPANY_SPOTLIGHT = "company_spotlight"


CATEGORY_TITLES: dict[Category, str] = {
    Category.FUNDRAISING: "Fundraising",
    Category.TALENT_LEADERSHIP: "Talent & Leadership Moves",
    Category.STARTUPS_HIRING: "Startups Hiring",
    Category.COMPANY_SPOTLIGHT: "Company Spotlight",
}


class RelevanceVerdict(StrEnum):
    RELEVANT = "relevant"
    IRRELEVANT = "irrelevant"


_UNKNOWN_VALUES = {
    "unknown",
    "n/a",
    "na",
    "none",
    "null",
    "not disclosed",
    "undisclosed",
    "not specified",
}


def _null_if_unknown(value):
    """Treat model placeholders as absent facts, never as text values."""
    if isinstance(value, str) and value.strip().lower() in _UNKNOWN_VALUES:
        return None
    return value


def _clean_list(values: list[str]) -> list[str]:
    """Drop blank and placeholder strings from a list of model values."""
    cleaned: list[str] = []
    for value in values:
        value = value.strip()
        if value and value.lower() not in _UNKNOWN_VALUES and value not in cleaned:
            cleaned.append(value)
    return cleaned


class ExtractedStoryBase(BaseModel):
    """Fields shared by every extracted story."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    headline: str = Field(min_length=3)
    summary: str = Field(min_length=1)
    # Source URLs are stamped from collected articles after extraction; the model
    # is not trusted to supply provenance. The field stays optional so a model
    # omitting it does not invalidate an otherwise correct story.
    source_urls: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_review: bool = True
    review_reason: str | None = None

    @field_validator("source_urls")
    @classmethod
    def _valid_source_urls(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for url in value:
            url = validate_http_url(url)
            if url not in cleaned:
                cleaned.append(url)
        return cleaned


class FundraisingStory(ExtractedStoryBase):
    category: Literal["fundraising"]
    company: str = Field(min_length=1)
    round: str | None = None
    amount: str | None = None
    investors: list[str] = Field(default_factory=list)

    @field_validator("round", "amount", mode="before")
    @classmethod
    def _blank_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return _null_if_unknown(value)

    @field_validator("investors")
    @classmethod
    def _clean_investors(cls, value: list[str]) -> list[str]:
        return _clean_list(value)


class TalentLeadershipStory(ExtractedStoryBase):
    category: Literal["talent_leadership"]
    person: str = Field(min_length=1)
    previous_role: str | None = None
    new_role: str | None = None

    @field_validator("previous_role", "new_role", mode="before")
    @classmethod
    def _blank_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return _null_if_unknown(value)


class StartupsHiringStory(ExtractedStoryBase):
    category: Literal["startups_hiring"]
    company: str = Field(min_length=1)
    stage: str | None = None
    notable_roles: list[str] = Field(default_factory=list)
    apply_or_source_url: str | None = None

    @field_validator("stage", mode="before")
    @classmethod
    def _blank_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return _null_if_unknown(value)

    @field_validator("notable_roles")
    @classmethod
    def _clean_roles(cls, value: list[str]) -> list[str]:
        return _clean_list(value)

    @field_validator("apply_or_source_url", mode="before")
    @classmethod
    def _clean_apply_url(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return _null_if_unknown(value)

    @field_validator("apply_or_source_url", mode="after")
    @classmethod
    def _valid_apply_url(cls, value: str | None) -> str | None:
        return validate_http_url(value) if value else None


class CompanySpotlightStory(ExtractedStoryBase):
    category: Literal["company_spotlight"]
    company: str = Field(min_length=1)
    what_they_do: str = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)


ExtractedStory = Annotated[
    Union[FundraisingStory, TalentLeadershipStory, StartupsHiringStory, CompanySpotlightStory],
    Field(discriminator="category"),
]


class ExtractionResponse(BaseModel):
    """Top-level LLM response contract (validated after JSON parsing)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    relevance: RelevanceVerdict = RelevanceVerdict.RELEVANT
    story: ExtractedStory | None = None
    reason: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _drop_story_for_irrelevant(cls, data):
        if isinstance(data, dict) and str(data.get("relevance", "")).lower() == "irrelevant":
            return {**data, "story": None}
        return data

    @model_validator(mode="after")
    def _consistent(self) -> "ExtractionResponse":
        if self.relevance is RelevanceVerdict.IRRELEVANT:
            object.__setattr__(self, "story", None)
            return self
        if self.story is None:
            raise ValueError("relevant response must include a structured story")
        return self


def story_summary(story: ExtractedStory) -> str:
    return story.summary


def story_company(story: ExtractedStory) -> str | None:
    if isinstance(story, (FundraisingStory, StartupsHiringStory, CompanySpotlightStory)):
        return story.company
    return None
