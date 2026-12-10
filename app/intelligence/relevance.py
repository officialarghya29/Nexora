"""Technology/startup relevance scoring and filtering."""

from __future__ import annotations

import re

_SIGNAL_TERMS: dict[str, float] = {
    # High-signal startup/tech vocabulary
    "startup": 2.0, "startups": 2.0, "funding": 2.0, "raises": 2.0, "raised": 2.0,
    "series a": 2.0, "series b": 2.0, "series c": 2.0, "seed round": 2.0,
    "venture capital": 2.0, "vc": 1.5, "investors": 1.5, "valuation": 1.5,
    "artificial intelligence": 2.0, " ai ": 1.5, "machine learning": 2.0,
    "software": 1.0, "saas": 1.5, "cloud": 1.0, "cybersecurity": 1.5,
    "semiconductor": 1.5, "chip": 1.0, "robotics": 1.5, "biotech": 1.5,
    "fintech": 1.5, "climate tech": 1.5, "developer": 1.0, "platform": 1.0,
    "appoints": 1.5, "appointed": 1.5, "hires": 1.5, "hiring": 1.5,
    "chief executive": 1.5, "cto": 1.5, "ceo": 1.5, "founder": 1.5,
    "acquisition": 1.5, "acquires": 1.5, "ipo": 1.5, "launches": 1.0,
    "technology": 1.0, "tech": 1.0, "innovation": 1.0, "engineer": 1.0,
    "product": 0.5, "data": 0.5, "business": 0.5, "company": 0.5,
}

_IRRELEVANT_TERMS = {
    "recipe", "celebrity", "sports", "football", "cricket", "movie", "box office",
    "horoscope", "weather forecast", "fashion week",
}
_IRRELEVANT_RE = re.compile(
    r"\b(?:" + "|".join(map(re.escape, sorted(_IRRELEVANT_TERMS))) + r")\b"
)


def relevance_score(title: str, text: str, category: str | None = None) -> float:
    """Heuristic 0..1 relevance score for technology/startup news."""
    haystack = f" {title} {text} ".lower()
    if _IRRELEVANT_RE.search(haystack):
        return 0.0
    matched = sum(weight for term, weight in _SIGNAL_TERMS.items() if term in haystack)
    if category in {"fundraising", "talent_leadership", "startups_hiring", "company_spotlight"}:
        matched += 1.0
    score = min(matched / 7.0, 1.0)
    return round(score, 3)


def is_relevant(title: str, text: str, threshold: float, category: str | None = None) -> bool:
    return relevance_score(title, text, category) >= threshold
