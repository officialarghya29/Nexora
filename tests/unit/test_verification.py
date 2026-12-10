"""Fact-grounding tests: verified, fabricated and conflicting claims."""

from __future__ import annotations

from app.intelligence.verifier import (
    VerificationEngine,
    amount_values,
    article_funding_amounts,
    phrase_coverage,
    round_key,
)
from app.models.extraction import (
    FundraisingStory,
    StartupsHiringStory,
    TalentLeadershipStory,
)
from app.models.story import StoryCluster
from app.models.verification import ClaimType, VerificationStatus
from tests.conftest import (
    HELIO_TEXT,
    HELIO_URL,
    LATTICE_TEXT,
    LATTICE_URL,
    NOVA_TC_URL,
    NOVA_TEXT,
    make_article,
    make_cluster,
    make_fundraising_story,
)

engine = VerificationEngine()


def test_verified_fundraising_story_is_fully_grounded():
    story = make_fundraising_story(source_urls=[NOVA_TC_URL])
    report = engine.verify(story, make_cluster(make_article()))

    assert report.status is VerificationStatus.VERIFIED
    assert report.needs_review is False
    assert report.confidence == 1.0
    assert report.source_urls_valid is True
    assert all(claim.verification_status is VerificationStatus.VERIFIED for claim in report.claims)


def test_fabricated_amount_is_detected_and_flagged():
    story = make_fundraising_story(amount="$99M")
    report = engine.verify(story, make_cluster(make_article()))

    amount_claim = next(claim for claim in report.claims if claim.claim_type is ClaimType.AMOUNT)
    assert amount_claim.verification_status is VerificationStatus.UNVERIFIED
    assert report.status is VerificationStatus.PARTIALLY_VERIFIED
    assert report.needs_review is True
    assert "amount" in (report.review_reason or "").lower()


def test_conflicting_amounts_across_sources_are_flagged():
    first = make_article(url=NOVA_TC_URL)
    conflicting_text = NOVA_TEXT.replace("$12 million", "$15 million")
    second = make_article(
        url="https://venturebeat.com/business/novaai-series-a/",
        text=conflicting_text,
        source_name="VentureBeat",
    )
    cluster = StoryCluster.create([first, second])
    report = engine.verify(make_fundraising_story(), cluster)

    assert report.status is VerificationStatus.CONFLICTING
    assert report.needs_review is True
    amount_claim = next(claim for claim in report.claims if claim.claim_type is ClaimType.AMOUNT)
    assert amount_claim.verification_status is VerificationStatus.CONFLICTING


def test_fabricated_investor_is_flagged():
    story = make_fundraising_story()
    story = story.model_copy(update={"investors": ["Vertex Ventures", "Ghost Capital"]})
    report = engine.verify(story, make_cluster(make_article()))

    ghost = next(claim for claim in report.claims if "Ghost" in claim.claim)
    assert ghost.verification_status is VerificationStatus.UNVERIFIED
    assert report.needs_review is True


def test_unsupported_leadership_role_is_flagged():
    story = TalentLeadershipStory(
        category="talent_leadership",
        headline="Helio Robotics appoints Mira Chen as CTO",
        summary="Mira Chen joined Helio Robotics as CTO.",
        source_urls=[HELIO_URL],
        person="Mira Chen",
        previous_role="chief executive officer at Zeta Corporation",
        new_role="chief technology officer",
    )
    report = engine.verify(story, make_cluster(make_article(url=HELIO_URL, title="Helio", text=HELIO_TEXT)))

    previous = next(claim for claim in report.claims if claim.claim_type is ClaimType.PREVIOUS_ROLE)
    assert previous.verification_status is not VerificationStatus.VERIFIED
    assert report.needs_review is True


def test_entirely_unsupported_story_is_unverified():
    story = TalentLeadershipStory(
        category="talent_leadership",
        headline="Unknown person joins unknown company",
        summary="A person joined a company.",
        source_urls=[HELIO_URL],
        person="Zephyr Quinn",
        previous_role="head of quantum at Nowhere Labs",
        new_role="chief strategy officer",
    )
    report = engine.verify(story, make_cluster(make_article(url=HELIO_URL, text=HELIO_TEXT)))

    assert report.status is VerificationStatus.UNVERIFIED
    assert report.needs_review is True


def test_corroboration_counts_distinct_source_domains():
    first = make_article(url=NOVA_TC_URL)
    second = make_article(
        url="https://venturebeat.com/business/novaai-series-a/",
        source_name="VentureBeat",
    )
    report = engine.verify(make_fundraising_story(), StoryCluster.create([first, second]))
    assert report.corroborating_sources == 2


def test_cited_url_not_in_cluster_is_marked_invalid():
    story = make_fundraising_story(
        source_urls=[NOVA_TC_URL, "https://other.example.com/invented"]
    )
    report = engine.verify(story, make_cluster(make_article()))
    assert report.source_urls_valid is False
    assert report.needs_review is True


def test_employment_stage_mismatch_is_not_verified():
    story = StartupsHiringStory(
        category="startups_hiring",
        headline="Lattice Labs is hiring engineers",
        summary="Lattice Labs is hiring 25 engineers.",
        source_urls=[LATTICE_URL],
        company="Lattice Labs",
        stage="Series C",
        notable_roles=["platform engineer"],
    )
    report = engine.verify(
        story, make_cluster(make_article(url=LATTICE_URL, title="Lattice", text=LATTICE_TEXT))
    )
    stage_claim = next(
        claim for claim in report.claims if claim.claim_type is ClaimType.EMPLOYMENT_STAGE
    )
    assert stage_claim.verification_status is VerificationStatus.UNVERIFIED
    assert report.needs_review is True


def test_amount_parsing_handles_formats():
    assert amount_values("raised $12 million and $1.5B") == {12_000_000, 1_500_000_000}
    assert amount_values("raised €5M and £2 million") == {5_000_000, 2_000_000}
    assert round_key("Series B round") == "series b"
    assert phrase_coverage("Mira Chen is the CTO", "Mira Chen") == 1.0
    assert article_funding_amounts("The company raised $12 million in Series A.") == {12_000_000}


def test_sentence_punctuation_and_entity_aliases_do_not_break_matching():
    assert phrase_coverage("led by Norwest and VanEck.", "VanEck") == 1.0
    assert phrase_coverage("Backed by Y Combinator.", "YC") == 1.0
    assert phrase_coverage("a16z led the round.", "Andreessen Horowitz") == 1.0


def test_unknown_placeholders_are_normalized_to_absent_facts():
    story = FundraisingStory(
        category="fundraising",
        headline="NovaAI raises funding",
        summary="NovaAI raised funding.",
        source_urls=[NOVA_TC_URL],
        company="NovaAI",
        round="Unknown",
        amount="N/A",
    )
    assert story.round is None
    assert story.amount is None
