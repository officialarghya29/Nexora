"""Render the validated Edition model as a professional newsletter."""

from __future__ import annotations

from urllib.parse import urlsplit

from app.models.edition import Edition, EditionStory
from app.models.extraction import (
    CompanySpotlightStory,
    FundraisingStory,
    StartupsHiringStory,
    TalentLeadershipStory,
)
from app.models.verification import ClaimType, VerificationStatus

_STATUS_LABEL = {
    VerificationStatus.VERIFIED: "verified",
    VerificationStatus.PARTIALLY_VERIFIED: "partially verified",
    VerificationStatus.UNVERIFIED: "unverified",
    VerificationStatus.CONFLICTING: "conflicting",
}


def _domain(url: str) -> str:
    return (urlsplit(url).hostname or url).replace("www.", "")


def _source_line(story: EditionStory) -> str:
    links = "; ".join(f"[{_domain(url)}]({url})" for url in story.source_urls)
    return f"**Sources:** {links}"


def _verification_line(story: EditionStory) -> str:
    label = _STATUS_LABEL.get(story.verification_status, str(story.verification_status))
    line = f"*Verification: {label} · confidence {story.confidence:.2f} · rank {story.ranking.total:.3f}*"
    if story.needs_review:
        reason = story.review_reason or "Automated checks could not fully confirm this item."
        line += f"\n\n> **Needs review:** {reason}"
    return line


def _amount(story: EditionStory, amount: str | None) -> str:
    if not amount:
        return "Not stated"
    for claim in story.claims:
        if claim.claim_type is ClaimType.AMOUNT and claim.verification_status is not VerificationStatus.VERIFIED:
            return f"{amount} (unverified)"
    return amount


def _story_block(story: EditionStory) -> str:
    payload = story.payload
    lines = [f"### {story.headline}", ""]

    if isinstance(payload, FundraisingStory):
        lines.append(
            f"**Company:** {payload.company}  \n"
            f"**Round:** {payload.round or 'Not stated'}  \n"
            f"**Amount:** {_amount(story, payload.amount)}  \n"
            f"**Investors:** {', '.join(payload.investors) if payload.investors else 'Not stated'}"
        )
    elif isinstance(payload, TalentLeadershipStory):
        lines.append(
            f"**Person:** {payload.person}  \n"
            f"**Previous role:** {payload.previous_role or 'Not stated'}  \n"
            f"**New role:** {payload.new_role or 'Not stated'}"
        )
    elif isinstance(payload, StartupsHiringStory):
        lines.append(
            f"**Company:** {payload.company}  \n"
            f"**Stage:** {payload.stage or 'Not stated'}  \n"
            f"**Notable roles:** {', '.join(payload.notable_roles) if payload.notable_roles else 'Not stated'}"
        )
        if payload.apply_or_source_url:
            lines.append(f"**Apply / source:** <{payload.apply_or_source_url}>")
    else:
        assert isinstance(payload, CompanySpotlightStory)
        lines.append(
            f"**Company:** {payload.company}  \n"
            f"**What they do:** {payload.what_they_do}  \n"
            f"**Why it matters:** {payload.why_it_matters}"
        )

    lines.extend(["", payload.summary, "", _source_line(story), "", _verification_line(story)])
    return "\n".join(lines)


def build_edition_markdown(edition: Edition) -> str:
    stats = edition.generation_statistics
    header = [
        "# Technology & Startup Intelligence",
        "",
        f"**Edition date:** {edition.publication_date.isoformat()}  ",
        f"**Generated:** {edition.generated_at.strftime('%Y-%m-%d %H:%M UTC')}  ",
        f"**Edition ID:** `{edition.edition_id}`  ",
        f"**Coverage:** {edition.total_stories} stories · {edition.source_count} sources · "
        f"{stats.duplicates_merged} duplicate article(s) merged",
        "",
        "---",
        "",
        "## Introduction",
        "",
        edition.introduction,
    ]
    sections: list[str] = []
    for section in edition.sections:
        if not section.stories:
            continue
        body = "\n\n".join(_story_block(story) for story in section.stories)
        sections.append(f"## {section.title}\n\n{body}\n")

    footer = [
        "---",
        "",
        "## Closing",
        "",
        edition.closing,
        "",
        "---",
        "",
        "*Every story above links to its original reporting. Items marked as needing review "
        "were not fully confirmed by the automated grounding checks and should be treated "
        "as unconfirmed until verified.*",
        "",
    ]

    if not sections:
        sections.append(
            "## No eligible stories\n\nNo collected story met the relevance, verification and "
            "editorial eligibility requirements for this edition. No stories were fabricated "
            "to fill this issue."
        )

    return "\n".join(header + [""] + sections + [""] + footer) + "\n"
