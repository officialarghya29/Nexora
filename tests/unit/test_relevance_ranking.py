"""Relevance filtering and explainable ranking tests."""

from __future__ import annotations

from datetime import timedelta

from app.intelligence.ranking import RankingEngine
from app.intelligence.relevance import relevance_score
from app.intelligence.verifier import VerificationReport
from app.models.edition import RankingScore
from app.models.verification import VerificationStatus
from tests.conftest import (
    DEFAULT_PUBLISHED,
    make_article,
    make_cluster,
    make_fundraising_story,
)

NOW = DEFAULT_PUBLISHED + timedelta(hours=1)


def _report(status: VerificationStatus, needs_review: bool | None = None) -> VerificationReport:
    story = make_fundraising_story()
    return VerificationReport(
        story=story,
        claims=[],
        status=status,
        confidence=1.0 if status is VerificationStatus.VERIFIED else 0.2,
        needs_review=(status is not VerificationStatus.VERIFIED) if needs_review is None else needs_review,
        review_reason=None,
        corroborating_sources=1,
        source_urls_valid=True,
    )


def test_relevance_prefers_startup_technology_news():
    tech = relevance_score(
        "AI startup raises Series A funding",
        "The machine learning company will hire engineers and expand its cloud platform.",
    )
    cooking = relevance_score(
        "Our favourite coffee brewing gadgets",
        "We tested espresso machines, pour-over kettles and grinders for home baristas.",
    )
    assert tech >= 0.5
    assert cooking < 0.3
    assert tech > cooking


def test_irrelevant_terms_match_whole_words_only():
    # "sports" must not match inside "transportation".
    transport = relevance_score(
        "Transportation startup raises Series A funding",
        "The logistics software company will hire engineers and expand its cloud platform.",
    )
    sports = relevance_score(
        "Sports team wins the championship",
        "A football club celebrated its victory after a dramatic final.",
    )
    assert transport >= 0.3
    assert sports == 0.0


def test_verified_story_outranks_unverified_story_with_same_inputs(settings):
    engine = RankingEngine(settings)
    story = make_fundraising_story()
    cluster = make_cluster(make_article())
    verified = engine.rank(story, cluster, _report(VerificationStatus.VERIFIED), 0.8, now=NOW)
    unverified = engine.rank(
        story, cluster, _report(VerificationStatus.UNVERIFIED), 0.8, now=NOW
    )
    assert verified.score.total > unverified.score.total


def test_recency_decays_with_age(settings):
    engine = RankingEngine(settings)
    story = make_fundraising_story()
    fresh = make_cluster(make_article(published_at=DEFAULT_PUBLISHED))
    old = make_cluster(make_article(published_at=DEFAULT_PUBLISHED - timedelta(days=7)))

    fresh_score = engine.rank(story, fresh, _report(VerificationStatus.VERIFIED), 0.8, now=NOW)
    old_score = engine.rank(story, old, _report(VerificationStatus.VERIFIED), 0.8, now=NOW)
    assert fresh_score.score.breakdown["recency"] > old_score.score.breakdown["recency"]
    assert fresh_score.score.total > old_score.score.total


def test_missing_date_gets_neutral_recency(settings):
    engine = RankingEngine(settings)
    cluster = make_cluster(make_article(published_at=None))
    candidate = engine.rank(
        make_fundraising_story(), cluster, _report(VerificationStatus.VERIFIED), 0.8, now=NOW
    )
    assert candidate.score.breakdown["recency"] == 0.35


def test_ranking_explanation_contains_breakdown_and_verification(settings):
    engine = RankingEngine(settings)
    candidate = engine.rank(
        make_fundraising_story(),
        make_cluster(make_article()),
        _report(VerificationStatus.VERIFIED),
        0.8,
        now=NOW,
    )
    assert isinstance(candidate.score, RankingScore)
    assert set(candidate.score.breakdown) == {
        "recency", "relevance", "signal", "corroboration", "completeness"
    }
    assert "verification=verified" in candidate.score.explanation
    assert 0 <= candidate.score.total <= 1


def test_more_complete_story_scores_higher_on_completeness(settings):
    engine = RankingEngine(settings)
    cluster = make_cluster(make_article())
    full = make_fundraising_story()
    sparse = full.model_copy(update={"round": None, "amount": None, "investors": []})
    full_candidate = engine.rank(full, cluster, _report(VerificationStatus.VERIFIED), 0.8, now=NOW)
    sparse_candidate = engine.rank(sparse, cluster, _report(VerificationStatus.VERIFIED), 0.8, now=NOW)
    assert (
        full_candidate.score.breakdown["completeness"]
        > sparse_candidate.score.breakdown["completeness"]
    )


def test_weights_are_normalized(tmp_path):
    from app.core.config import Settings

    settings = Settings(
        weight_recency=2, weight_relevance=1, weight_signal=1, weight_corroboration=1, weight_completeness=1
    )
    weights = settings.ranking_weights
    assert abs(sum(weights.values()) - 1.0) < 1e-9
    assert abs(weights["recency"] - 1 / 3) < 1e-9


def test_order_returns_descending_scores(settings):
    engine = RankingEngine(settings)
    cluster = make_cluster(make_article())
    high = engine.rank(
        make_fundraising_story(), cluster, _report(VerificationStatus.VERIFIED), 0.9, now=NOW
    )
    low = engine.rank(
        make_fundraising_story(), cluster, _report(VerificationStatus.UNVERIFIED), 0.4, now=NOW
    )
    ordered = engine.order([low, high])
    assert ordered[0].score.total >= ordered[1].score.total
