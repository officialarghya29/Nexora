"""Serialize the validated Edition model into the public JSON contract."""

from __future__ import annotations

from typing import Any

from app.models.edition import Edition, EditionStory
from app.models.extraction import (
    CompanySpotlightStory,
    FundraisingStory,
    StartupsHiringStory,
    TalentLeadershipStory,
)
from app.models.verification import VerificationStatus


def _story_details(story: EditionStory) -> dict[str, Any]:
    payload = story.payload
    if isinstance(payload, FundraisingStory):
        details: dict[str, Any] = {
            "company": payload.company,
            "round": payload.round,
            "amount": payload.amount,
            "investors": payload.investors,
        }
    elif isinstance(payload, TalentLeadershipStory):
        details = {
            "person": payload.person,
            "previous_role": payload.previous_role,
            "new_role": payload.new_role,
        }
    elif isinstance(payload, StartupsHiringStory):
        details = {
            "company": payload.company,
            "stage": payload.stage,
            "notable_roles": payload.notable_roles,
            "apply_or_source_url": payload.apply_or_source_url,
        }
    else:
        assert isinstance(payload, CompanySpotlightStory)
        details = {
            "company": payload.company,
            "what_they_do": payload.what_they_do,
            "why_it_matters": payload.why_it_matters,
        }
    return details


def build_story_payload(story: EditionStory) -> dict[str, Any]:
    details = _story_details(story)
    amount_unverified = False
    for claim in story.claims:
        if str(claim.claim_type) == "amount" and claim.verification_status is not VerificationStatus.VERIFIED:
            amount_unverified = True
    return {
        "story_id": story.story_id,
        "category": str(story.category),
        "headline": story.headline,
        "summary": story.payload.summary,
        "details": details,
        "source_urls": story.source_urls,
        "source_names": story.source_names,
        "verification_status": str(story.verification_status),
        "confidence": story.confidence,
        "needs_review": story.needs_review,
        "review_reason": story.review_reason,
        "amount_unverified": amount_unverified,
        "ranking": {
            "score": story.ranking.total,
            "breakdown": story.ranking.breakdown,
            "explanation": story.ranking.explanation,
        },
        "claims": [claim.model_dump(mode="json") for claim in story.claims],
        "published_at": story.published_at.isoformat() if story.published_at else None,
    }


def build_edition_json(edition: Edition) -> dict[str, Any]:
    return {
        "edition_id": edition.edition_id,
        "title": edition.title,
        "generated_at": edition.generated_at.isoformat(),
        "publication_date": edition.publication_date.isoformat(),
        "introduction": edition.introduction,
        "closing": edition.closing,
        "categories": {
            str(section.category): [build_story_payload(story) for story in section.stories]
            for section in edition.sections
            if section.stories
        },
        "total_stories": edition.total_stories,
        "source_count": edition.source_count,
        "generation_statistics": edition.generation_statistics.model_dump(mode="json"),
    }
