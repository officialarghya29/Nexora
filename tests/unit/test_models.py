"""Data contract validation tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models.article import Article
from app.models.edition import Edition, EditionStory, GenerationStatistics
from app.models.extraction import (
    Category,
    ExtractionResponse,
    FundraisingStory,
    StartupsHiringStory,
)
from app.models.story import MergeEvidence, StoryCluster
from app.models.verification import ClaimType, ClaimVerification, VerificationStatus
from tests.conftest import (
    DEFAULT_PUBLISHED,
    NOVA_TC_URL,
    make_article,
    make_edition,
    make_fundraising_story,
)


def test_article_creation_is_stable_and_normalized():
    article = make_article()
    same = make_article()
    assert article.id == same.id
    assert article.content_hash == same.content_hash
    assert article.published_at == DEFAULT_PUBLISHED
    assert article.published_at.tzinfo == timezone.utc


def test_tracking_parameters_do_not_change_article_identity():
    base = make_article(url=NOVA_TC_URL)
    tracked = make_article(url=NOVA_TC_URL + "&utm_content=variant")
    assert base.canonical_url == tracked.canonical_url
    assert base.id == tracked.id
    assert tracked.url.endswith("utm_content=variant")  # original link preserved


def test_article_rejects_empty_title():
    with pytest.raises(ValidationError):
        Article.create(title="   ", url=NOVA_TC_URL, source_name="Test", clean_text="body " * 50)


def test_article_rejects_invalid_url():
    with pytest.raises(ValueError):
        Article.create(title="Title", url="not-a-url", source_name="Test", clean_text="body " * 50)


def test_article_accepts_missing_publication_date():
    article = make_article(published_at=None)
    assert article.published_at is None


def test_article_converts_naive_timestamps_to_utc():
    article = make_article(published_at=datetime(2026, 1, 2, 3, 4, 5))
    assert article.published_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def test_article_rejects_empty_body():
    with pytest.raises(ValidationError):
        Article.create(title="Title", url=NOVA_TC_URL, source_name="Test", clean_text="   ")


def test_story_cluster_preserves_multiple_original_links():
    first = make_article(url=NOVA_TC_URL)
    second = make_article(url=NOVA_TC_URL + "&utm_content=other")
    cluster = StoryCluster.create([first, second])
    assert len(cluster.articles) == 2
    assert len(cluster.source_urls) == 2
    assert cluster.primary_title


def test_story_cluster_requires_articles():
    with pytest.raises(ValueError):
        StoryCluster.create([])


def test_merge_evidence_requires_explanation():
    with pytest.raises(ValidationError):
        MergeEvidence(method="canonical_url", article_ids=["a"], explanation="")


def test_fundraising_story_validation_and_optional_nulls():
    story = FundraisingStory(
        category="fundraising",
        headline="Acme raises a seed round",
        summary="Acme raised funding.",
        source_urls=[NOVA_TC_URL],
        company="Acme",
        round=None,
        amount=None,
        investors=[],
    )
    assert story.round is None and story.amount is None
    assert story.needs_review is True


def test_fundraising_story_requires_company():
    with pytest.raises(ValidationError):
        FundraisingStory(
            category="fundraising",
            headline="Acme raises a seed round",
            summary="Acme raised funding.",
            source_urls=[NOVA_TC_URL],
            round="Seed",
        )


def test_investors_are_cleaned_and_deduplicated():
    story = make_fundraising_story()
    cleaned = FundraisingStory(
        category="fundraising",
        headline=story.headline,
        summary=story.summary,
        source_urls=story.source_urls,
        company="Acme",
        investors=[" Vertex Ventures ", "", "unknown", "Vertex Ventures", "BrightPath"],
    )
    assert cleaned.investors == ["Vertex Ventures", "BrightPath"]


def test_startups_hiring_rejects_invalid_apply_url():
    with pytest.raises(ValidationError):
        StartupsHiringStory(
            category="startups_hiring",
            headline="Lattice is hiring engineers",
            summary="Lattice is hiring.",
            source_urls=[NOVA_TC_URL],
            company="Lattice",
            apply_or_source_url="javascript:alert(1)",
        )


def test_extraction_response_discriminates_categories():
    response = ExtractionResponse.model_validate(
        {
            "relevance": "relevant",
            "story": {
                "category": "talent_leadership",
                "headline": "Helio appoints a CTO",
                "summary": "Helio appointed Mira Chen.",
                "source_urls": [NOVA_TC_URL],
                "person": "Mira Chen",
                "previous_role": None,
                "new_role": "chief technology officer",
            },
        }
    )
    assert response.story is not None
    assert str(response.story.category) == "talent_leadership"


def test_extraction_response_rejects_unknown_category():
    with pytest.raises(ValidationError):
        ExtractionResponse.model_validate(
            {
                "relevance": "relevant",
                "story": {
                    "category": "sports",
                    "headline": "Something happened",
                    "summary": "Something happened.",
                    "source_urls": [NOVA_TC_URL],
                },
            }
        )


def test_irrelevant_response_drops_any_story():
    response = ExtractionResponse.model_validate(
        {"relevance": "irrelevant", "story": {"category": "fundraising"}, "reason": "not news"}
    )
    assert response.story is None


def test_relevant_response_without_story_is_rejected():
    with pytest.raises(ValidationError):
        ExtractionResponse.model_validate({"relevance": "relevant", "story": None})


def test_claim_verification_model():
    claim = ClaimVerification(
        claim="Funding amount: $12M",
        claim_type=ClaimType.AMOUNT,
        source_url=NOVA_TC_URL,
        evidence="raised $12 million in Series A funding",
        verification_status=VerificationStatus.VERIFIED,
        confidence=1.0,
    )
    assert claim.claim_type is ClaimType.AMOUNT


def test_edition_totals_and_json_roundtrip():
    edition = make_edition()
    assert edition.total_stories == 1
    assert len(edition.sections) == 4
    restored = Edition.model_validate_json(edition.model_dump_json())
    assert restored.edition_id == edition.edition_id
    assert restored.total_stories == 1


def test_edition_story_category_must_match_payload():
    edition = make_edition()
    story = edition.stories[0]
    with pytest.raises(ValidationError):
        EditionStory(
            story_id=story.story_id,
            category=Category.TALENT_LEADERSHIP,
            headline=story.headline,
            payload=story.payload,
            source_urls=story.source_urls,
            ranking=story.ranking,
        )


def test_generation_statistics_defaults_are_honest():
    stats = GenerationStatistics()
    assert stats.llm_usage_available is False
    assert stats.llm_cost_estimate is None
    assert stats.items_published == 0
