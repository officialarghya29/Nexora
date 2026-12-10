"""Verification data contract: fact grounding is recorded separately from extraction."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.article import validate_http_url


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    PARTIALLY_VERIFIED = "partially_verified"
    UNVERIFIED = "unverified"
    CONFLICTING = "conflicting"


class ClaimType(StrEnum):
    COMPANY = "company"
    PERSON = "person"
    AMOUNT = "amount"
    FUNDING_ROUND = "funding_round"
    INVESTOR = "investor"
    PREVIOUS_ROLE = "previous_role"
    NEW_ROLE = "new_role"
    COMPANY_DESCRIPTION = "company_description"
    HIRING_POSITION = "hiring_position"
    EMPLOYMENT_STAGE = "employment_stage"
    EVENT_DETAIL = "event_detail"
    SOURCE_URL = "source_url"


class ClaimVerification(BaseModel):
    """One factual claim checked against the collected source text."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim: str = Field(min_length=1)
    claim_type: ClaimType
    source_url: str
    evidence: str | None = None
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    review_reason: str | None = None
    corroborating_sources: int = Field(default=0, ge=0)
    checked_at: datetime | None = None

    @field_validator("source_url")
    @classmethod
    def _valid_url(cls, value: str) -> str:
        return validate_http_url(value)
