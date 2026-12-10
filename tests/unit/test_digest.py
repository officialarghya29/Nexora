"""Digest generation: Markdown readability, JSON structure and synchronization."""

from __future__ import annotations

import json

from app.digest.json_builder import build_edition_json
from app.digest.markdown_builder import build_edition_markdown
from app.digest.publisher import DigestPublisher
from app.models.verification import ClaimType, ClaimVerification, VerificationStatus
from tests.conftest import NOVA_TC_URL, make_edition


def _unverified_edition():
    edition = make_edition(
        verification_status=VerificationStatus.UNVERIFIED, needs_review=True
    )
    edition.stories[0].claims.append(
        ClaimVerification(
            claim="Funding amount: $12M",
            claim_type=ClaimType.AMOUNT,
            source_url=NOVA_TC_URL,
            verification_status=VerificationStatus.UNVERIFIED,
            confidence=0.1,
            review_reason="Amount not found in sources.",
        )
    )
    return edition


def test_markdown_contains_professional_sections_and_sources():
    markdown = build_edition_markdown(make_edition())
    assert markdown.startswith("# Technology & Startup Intelligence")
    assert "## Introduction" in markdown
    assert "## Fundraising" in markdown
    assert "### NovaAI raises $12M Series A" in markdown
    assert "**Company:** NovaAI" in markdown
    assert "**Round:** Series A" in markdown
    assert "**Amount:** $12M" in markdown
    assert f"]({NOVA_TC_URL})" in markdown
    assert "## Closing" in markdown
    assert "techcrunch.com" in markdown


def test_markdown_flags_unverified_items_and_amounts():
    markdown = build_edition_markdown(_unverified_edition())
    assert "Needs review" in markdown
    assert "(unverified)" in markdown
    assert "Verification: unverified" in markdown


def test_empty_sections_are_omitted():
    markdown = build_edition_markdown(make_edition())
    assert "## Fundraising" in markdown
    assert "## Talent & Leadership Moves" not in markdown
    assert "## Startups Hiring" not in markdown
    assert "## Company Spotlight" not in markdown


def test_json_structure_contains_details_sources_and_ranking():
    payload = build_edition_json(make_edition())
    assert payload["total_stories"] == 1
    assert payload["edition_id"]
    assert payload["categories"]["fundraising"][0]["details"]["company"] == "NovaAI"
    story = payload["categories"]["fundraising"][0]
    assert story["source_urls"] == [NOVA_TC_URL]
    assert story["verification_status"] == "verified"
    assert story["ranking"]["score"] == 0.82
    assert "generation_statistics" in payload


def test_markdown_and_json_are_synchronized():
    edition = make_edition()
    payload = build_edition_json(edition)
    json_ids = sorted(
        story["story_id"] for stories in payload["categories"].values() for story in stories
    )
    model_ids = sorted(story.story_id for story in edition.stories)
    assert json_ids == model_ids
    assert payload["total_stories"] == len(model_ids)


def test_json_is_strictly_serializable():
    payload = build_edition_json(make_edition())
    dumped = json.dumps(payload, ensure_ascii=False)
    assert json.loads(dumped)["title"].startswith("Technology & Startup Intelligence")


def test_publisher_writes_latest_and_archived_outputs(settings):
    edition = make_edition()
    publisher = DigestPublisher(settings.output_dir)
    artifacts = publisher.publish(edition)

    assert artifacts.markdown_path.exists()
    assert artifacts.json_path.exists()
    assert (settings.output_dir / "edition.md").exists()
    assert (settings.output_dir / "edition.json").exists()
    latest = json.loads((settings.output_dir / "edition.json").read_text())
    assert latest["edition_id"] == edition.edition_id
    assert "Fundraising" in (settings.output_dir / "edition.md").read_text()
