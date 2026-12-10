"""Explainable, weighted news ranking with verification as a hard signal."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

from app.core.config import Settings
from app.intelligence.verifier import VerificationReport
from app.models.edition import RankingScore
from app.models.extraction import (
    CompanySpotlightStory,
    ExtractedStory,
    FundraisingStory,
    StartupsHiringStory,
    TalentLeadershipStory,
)
from app.models.story import StoryCluster
from app.models.verification import VerificationStatus

_CATEGORY_SIGNAL = {
    "fundraising": 0.80,
    "company_spotlight": 0.70,
    "talent_leadership": 0.65,
    "startups_hiring": 0.60,
}
_VERIFICATION_FACTOR = {
    VerificationStatus.VERIFIED: 1.0,
    VerificationStatus.PARTIALLY_VERIFIED: 0.6,
    VerificationStatus.UNVERIFIED: 0.2,
    VerificationStatus.CONFLICTING: 0.0,
}
_VERIFICATION_MULTIPLIER = {
    VerificationStatus.VERIFIED: 1.0,
    VerificationStatus.PARTIALLY_VERIFIED: 0.9,
    VerificationStatus.UNVERIFIED: 0.75,
    VerificationStatus.CONFLICTING: 0.6,
}


@dataclass
class RankedCandidate:
    story: ExtractedStory
    cluster: StoryCluster
    verification: VerificationReport
    relevance: float
    score: RankingScore


def _completeness(story: ExtractedStory) -> float:
    if isinstance(story, FundraisingStory):
        optional = [story.round, story.amount, bool(story.investors)]
        base = 0.5 + 0.5 * (sum(value is not None and value != [] and value is not False for value in optional) / 3)
    elif isinstance(story, TalentLeadershipStory):
        optional = [story.previous_role, story.new_role]
        base = 0.5 + 0.5 * (sum(value is not None for value in optional) / 2)
    elif isinstance(story, StartupsHiringStory):
        optional = [story.stage, bool(story.notable_roles), story.apply_or_source_url]
        base = 0.5 + 0.5 * (sum(value is not None and value != [] for value in optional) / 3)
    elif isinstance(story, CompanySpotlightStory):
        base = 0.9
    else:  # pragma: no cover - the union is exhaustive
        base = 0.5
    length_factor = min(len(story.summary) / 280, 1.0)
    return round(min(1.0, 0.75 * base + 0.25 * length_factor), 3)


def _recency(published_at: datetime | None, now: datetime) -> float:
    if published_at is None:
        return 0.35
    age_hours = max((now - published_at).total_seconds() / 3600, 0.0)
    return round(math.exp(-math.log(2) * age_hours / 72), 3)


class RankingEngine:
    """Configurable weighted ranking; every score is explainable."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def rank(
        self,
        story: ExtractedStory,
        cluster: StoryCluster,
        verification: VerificationReport,
        relevance: float,
        now: datetime | None = None,
    ) -> RankedCandidate:
        now = now or datetime.now(timezone.utc)
        weights = self.settings.ranking_weights
        recency = _recency(cluster.published_at, now)
        signal = round(
            0.45 * _CATEGORY_SIGNAL.get(str(story.category), 0.5)
            + 0.55 * _VERIFICATION_FACTOR.get(verification.status, 0.0),
            3,
        )
        domains = {article.domain for article in cluster.articles if article.domain}
        corroboration = round(min(1.0, 0.3 + 0.35 * (len(domains) - 1)), 3) if domains else 0.0
        completeness = _completeness(story)

        breakdown = {
            "recency": recency,
            "relevance": round(relevance, 3),
            "signal": signal,
            "corroboration": corroboration,
            "completeness": completeness,
        }
        weighted = sum(weights[key] * breakdown[key] for key in weights)
        multiplier = _VERIFICATION_MULTIPLIER.get(verification.status, 0.5)
        total = round(min(max(weighted * multiplier, 0.0), 1.0), 4)

        explanation = (
            f"score={total:.3f} from " + ", ".join(
                f"{key}={breakdown[key]:.2f}×{weights[key]:.2f}" for key in weights
            ) + f"; verification={verification.status} (×{multiplier:.2f})"
        )
        return RankedCandidate(
            story=story,
            cluster=cluster,
            verification=verification,
            relevance=round(relevance, 3),
            score=RankingScore(total=total, breakdown=breakdown, explanation=explanation),
        )

    def order(self, candidates: list[RankedCandidate]) -> list[RankedCandidate]:
        return sorted(
            candidates,
            key=lambda candidate: (
                candidate.score.total,
                candidate.cluster.published_at.timestamp()
                if candidate.cluster.published_at
                else 0.0,
            ),
            reverse=True,
        )
