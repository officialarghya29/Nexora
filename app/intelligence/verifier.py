"""Deterministic fact grounding against the collected source articles."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone

from app.models.article import Article
from app.models.extraction import (
    CompanySpotlightStory,
    ExtractedStory,
    FundraisingStory,
    StartupsHiringStory,
    TalentLeadershipStory,
)
from app.models.story import StoryCluster
from app.models.verification import (
    ClaimType,
    ClaimVerification,
    VerificationStatus,
)
from app.processing.similarity import significant_tokens

_AMOUNT_RE = re.compile(
    r"(?:[$€£]|usd|eur|gbp)?\s?(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand|m|bn|b|k)?",
    re.IGNORECASE,
)
_MULTIPLIERS = {
    "million": 1_000_000, "m": 1_000_000,
    "billion": 1_000_000_000, "bn": 1_000_000_000, "b": 1_000_000_000,
    "thousand": 1_000, "k": 1_000,
}
_SERIES_RE = re.compile(r"\bseries\s+([a-z])\b", re.IGNORECASE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_FUNDING_CUE_RE = re.compile(
    r"\b(raise[sd]?|raising|funding|round|investment|invested|backed)\b", re.IGNORECASE
)


def normalize_phrase(text: str) -> str:
    text = unicodedata.normalize("NFKC", (text or "").lower())
    text = text.replace("&", " and ")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$%.\s-]", " ", text)).strip()


def _canonical_entities(text: str) -> str:
    text = normalize_phrase(text)
    text = re.sub(r"\ba16z\b", "andreessen horowitz", text)
    text = re.sub(r"\by combinator\b", "ycombinator", text)
    text = re.sub(r"\byc\b", "ycombinator", text)
    return text


def phrase_coverage(text: str, phrase: str) -> float:
    """Fraction of a phrase's significant tokens present in the text."""
    wanted = significant_tokens(_canonical_entities(phrase))
    if not wanted:
        return 0.0
    haystack = significant_tokens(_canonical_entities(text))
    return len(wanted & haystack) / len(wanted)


def amount_values(text: str) -> set[float]:
    values: set[float] = set()
    for match in _AMOUNT_RE.finditer(text or ""):
        try:
            number = float(match.group(1).replace(",", ""))
        except ValueError:
            continue
        suffix = (match.group(2) or "").lower()
        values.add(number * _MULTIPLIERS.get(suffix, 1))
    return values


def article_funding_amounts(text: str) -> set[float]:
    """Amounts mentioned in funding sentences of a single article."""
    amounts: set[float] = set()
    for sentence in _SENTENCE_SPLIT.split(text or ""):
        if _FUNDING_CUE_RE.search(sentence):
            amounts |= amount_values(sentence)
    return amounts


def round_key(text: str) -> str | None:
    match = _SERIES_RE.search(text or "")
    if match:
        return f"series {match.group(1).lower()}"
    tokens = significant_tokens(text)
    return " ".join(sorted(tokens)) if tokens else None


def evidence_sentence(text: str, phrase: str) -> str | None:
    for sentence in _SENTENCE_SPLIT.split(text or ""):
        if phrase_coverage(sentence, phrase) >= 0.6:
            return sentence.strip()[:280]
    return None


@dataclass
class VerificationReport:
    story: ExtractedStory
    claims: list[ClaimVerification]
    status: VerificationStatus
    confidence: float
    needs_review: bool
    review_reason: str | None
    corroborating_sources: int
    source_urls_valid: bool


@dataclass
class _Check:
    claim: str
    claim_type: ClaimType
    value: str
    threshold: float = 1.0  # required token coverage for a verified match
    numeric: bool = False
    allow_partial: bool = True


class VerificationEngine:
    """Checks extracted claims against article text; never trusts the LLM."""

    def verify(self, story: ExtractedStory, cluster: StoryCluster) -> VerificationReport:
        checks = self._claim_checks(story)
        claims: list[ClaimVerification] = []
        now = datetime.now(timezone.utc)

        conflicting_amounts: list[float] = []
        if any(check.claim_type is ClaimType.AMOUNT for check in checks):
            per_article: list[float] = []
            for article in cluster.articles:
                values = article_funding_amounts(article.clean_text)
                if len(values) == 1:
                    per_article.extend(values)
            distinct = sorted(set(per_article))
            if len(distinct) >= 2:
                conflicting_amounts = distinct

        for check in checks:
            claim = self._verify_check(check, cluster.articles, now)
            if check.claim_type is ClaimType.AMOUNT and conflicting_amounts:
                claim = claim.model_copy(
                    update={
                        "verification_status": VerificationStatus.CONFLICTING,
                        "confidence": 0.2,
                        "review_reason": "Sources report different funding amounts: "
                        + ", ".join(f"${value:,.0f}" for value in conflicting_amounts),
                    }
                )
            claims.append(claim)

        source_urls_valid = all(url in cluster.source_urls for url in story.source_urls)
        statuses = [claim.verification_status for claim in claims]
        if VerificationStatus.CONFLICTING in statuses:
            status = VerificationStatus.CONFLICTING
        elif statuses and all(item is VerificationStatus.VERIFIED for item in statuses):
            status = VerificationStatus.VERIFIED
        elif any(
            item in {VerificationStatus.VERIFIED, VerificationStatus.PARTIALLY_VERIFIED}
            for item in statuses
        ):
            status = VerificationStatus.PARTIALLY_VERIFIED
        else:
            status = VerificationStatus.UNVERIFIED

        confidence = (
            round(sum(claim.confidence for claim in claims) / len(claims), 3) if claims else 0.0
        )
        reasons: list[str] = []
        if not source_urls_valid:
            reasons.append("One or more cited source URLs were not part of the collected cluster.")
        unverified = [
            claim.claim
            for claim in claims
            if claim.verification_status
            in {VerificationStatus.UNVERIFIED, VerificationStatus.CONFLICTING}
        ]
        if unverified:
            reasons.append("Unverified or conflicting claims: " + "; ".join(unverified[:4]))
        if story.review_reason:
            reasons.append(story.review_reason)
        needs_review = (
            status is not VerificationStatus.VERIFIED
            or not source_urls_valid
            or bool(story.review_reason)
        )

        corroborating_sources = len(
            {
                article.domain
                for article in cluster.articles
                if self._story_matches_identity(story, article.clean_text)
            }
        )
        updated_story = story.model_copy(
            update={
                "verification_status": status,
                "confidence": confidence,
                "needs_review": needs_review,
                "review_reason": " ".join(dict.fromkeys(reasons)) or None,
            }
        )
        return VerificationReport(
            story=updated_story,
            claims=claims,
            status=status,
            confidence=confidence,
            needs_review=needs_review,
            review_reason=updated_story.review_reason,
            corroborating_sources=max(corroborating_sources, 1),
            source_urls_valid=source_urls_valid,
        )

    # ------------------------------------------------------------------
    def _claim_checks(self, story: ExtractedStory) -> list[_Check]:
        checks: list[_Check] = []
        if isinstance(story, FundraisingStory):
            checks.append(
                _Check(f"Company: {story.company}", ClaimType.COMPANY, story.company, allow_partial=False)
            )
            if story.round:
                checks.append(
                    _Check(f"Funding round: {story.round}", ClaimType.FUNDING_ROUND, story.round, 0.5)
                )
            if story.amount:
                checks.append(
                    _Check(f"Funding amount: {story.amount}", ClaimType.AMOUNT, story.amount, numeric=True)
                )
            for investor in story.investors:
                checks.append(
                    _Check(f"Investor: {investor}", ClaimType.INVESTOR, investor, allow_partial=False)
                )
        elif isinstance(story, TalentLeadershipStory):
            checks.append(
                _Check(f"Person: {story.person}", ClaimType.PERSON, story.person, allow_partial=False)
            )
            if story.previous_role:
                checks.append(
                    _Check(
                        f"Previous role: {story.previous_role}",
                        ClaimType.PREVIOUS_ROLE,
                        story.previous_role,
                        0.75,
                        allow_partial=False,
                    )
                )
            if story.new_role:
                checks.append(
                    _Check(
                        f"New role: {story.new_role}",
                        ClaimType.NEW_ROLE,
                        story.new_role,
                        0.75,
                        allow_partial=False,
                    )
                )
        elif isinstance(story, StartupsHiringStory):
            checks.append(
                _Check(f"Company: {story.company}", ClaimType.COMPANY, story.company, allow_partial=False)
            )
            if story.stage:
                checks.append(
                    _Check(f"Company stage: {story.stage}", ClaimType.EMPLOYMENT_STAGE, story.stage, 0.6)
                )
            for role in story.notable_roles:
                checks.append(
                    _Check(f"Hiring role: {role}", ClaimType.HIRING_POSITION, role, 0.6)
                )
        elif isinstance(story, CompanySpotlightStory):
            checks.append(
                _Check(f"Company: {story.company}", ClaimType.COMPANY, story.company, allow_partial=False)
            )
            checks.append(
                _Check(
                    f"Company description: {story.what_they_do}",
                    ClaimType.COMPANY_DESCRIPTION,
                    story.what_they_do,
                    0.6,
                )
            )
        return checks

    def _story_matches_identity(self, story: ExtractedStory, text: str) -> bool:
        if isinstance(story, TalentLeadershipStory):
            return phrase_coverage(text, story.person) >= 0.99
        if isinstance(story, (FundraisingStory, StartupsHiringStory, CompanySpotlightStory)):
            return phrase_coverage(text, story.company) >= 0.99
        return False

    def _verify_check(
        self, check: _Check, articles: list[Article], now: datetime
    ) -> ClaimVerification:
        best_match: Article | None = None
        best_coverage = 0.0
        best_evidence: str | None = None
        matches = 0

        for article in articles:
            coverage, evidence = self._match(check, article.clean_text)
            if coverage >= 0.99:
                matches += 1
            if coverage > best_coverage:
                best_coverage = coverage
                best_match = article
                best_evidence = evidence

        if best_match is None:
            best_match = articles[0]
        source_url = best_match.url

        if best_coverage >= check.threshold:
            status = VerificationStatus.VERIFIED
            confidence = 1.0
            reason = None
        elif check.allow_partial and best_coverage >= 0.4:
            status = VerificationStatus.PARTIALLY_VERIFIED
            confidence = 0.5
            reason = "Only part of the claim could be matched to the source text."
        else:
            status = VerificationStatus.UNVERIFIED
            confidence = 0.1
            reason = "Claim text was not found in the collected source articles."

        return ClaimVerification(
            claim=check.claim,
            claim_type=check.claim_type,
            source_url=source_url,
            evidence=best_evidence,
            verification_status=status,
            confidence=confidence,
            review_reason=reason,
            corroborating_sources=matches,
            checked_at=now,
        )

    def _match(self, check: _Check, text: str) -> tuple[float, str | None]:
        if check.numeric:
            claimed = amount_values(check.value)
            found = amount_values(text)
            if claimed and claimed & found:
                match = next(iter(claimed & found))
                sentence = next(
                    (s for s in _SENTENCE_SPLIT.split(text) if match in amount_values(s)),
                    None,
                )
                return 1.0, sentence.strip()[:280] if sentence else None
            return 0.0, None
        if check.claim_type in {ClaimType.FUNDING_ROUND, ClaimType.EMPLOYMENT_STAGE}:
            wanted = round_key(check.value)
            if wanted:
                if re.search(rf"\b{re.escape(wanted)}\b", text.lower()):
                    return 1.0, evidence_sentence(text, check.value)
                # "Series C" must not match "Series B" just because the word
                # "series" is present.
                if wanted.startswith("series "):
                    return 0.0, None
        coverage = phrase_coverage(text, check.value)
        evidence = evidence_sentence(text, check.value)
        return coverage, evidence
