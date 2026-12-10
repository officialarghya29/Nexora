"""Prompt construction for strict, source-grounded extraction."""

from __future__ import annotations

from app.models.story import StoryCluster
from app.processing.text_cleaner import truncate_text

SYSTEM_PROMPT = """You are a precise newsroom information-extraction system.
You receive one news story cluster consisting of articles from one or more sources.

Absolute rules:
1. Use ONLY information explicitly present in the supplied article text.
2. Never invent a company, person, funding amount, round, investor, job title,
   previous role, date, URL or any other fact.
3. If a detail is not stated, return null (or [] for a list). Do not guess.
4. Do not force a story into a category. If the story is not clearly about
   startup/technology fundraising, a talent or leadership move, startup hiring,
   or a company spotlight, return {"relevance": "irrelevant", "story": null}.
5. Cite only URLs from the supplied "Allowed source URLs" list.
6. Summaries must be factual, concise and free of speculation or generic filler.
7. Output one JSON object and nothing else. No markdown fences, no commentary.

Categories and required fields:
- "fundraising": company (string, required), round (string|null), amount
  (string|null), investors (array of strings, [] if unknown), summary (string,
  required), headline (string, required).
- "talent_leadership": person (string, required), previous_role (string|null),
  new_role (string|null), summary (string, required), headline (string, required).
- "startups_hiring": company (string, required), stage (string|null),
  notable_roles (array of strings), apply_or_source_url (URL|null), summary
  (string, required), headline (string, required).
- "company_spotlight": company (string, required), what_they_do (string,
  required), why_it_matters (string, required), summary (string, required),
  headline (string, required).

Every story object also contains: "category" and may include "confidence"
between 0 and 1. You may omit "source_urls"; the collector stamps verified
collected URLs. Never include extra keys.
"""

JSON_SHAPE = """Return exactly this top-level shape:
{"relevance": "relevant" | "irrelevant",
 "story": { ...category-specific object... } | null,
 "reason": "short explanation when irrelevant, otherwise null"}"""


def build_extraction_prompt(cluster: StoryCluster, max_chars: int = 12000) -> str:
    allowed = "\n".join(f"- {url}" for url in cluster.source_urls)
    header = (
        f"{JSON_SHAPE}\n\n"
        f"Story cluster title: {cluster.primary_title}\n"
        f"Allowed source URLs (cite only these):\n{allowed}\n\n"
        "Articles:\n"
    )
    blocks: list[str] = []
    remaining = max(max_chars - len(header), 1000)
    # Give the longest (most informative) article the first share of the budget.
    ordered = sorted(cluster.articles, key=lambda article: len(article.clean_text), reverse=True)
    per_article = max(remaining // max(len(ordered), 1), 1200)
    for article in ordered:
        block_header = (
            f"\n--- ARTICLE ---\n"
            f"Source: {article.source_name}\n"
            f"URL: {article.url}\n"
            f"Published: {article.published_at.isoformat() if article.published_at else 'unknown'}\n"
            f"Title: {article.title}\n"
            f"Text:\n"
        )
        body = truncate_text(article.clean_text, per_article)
        blocks.append(block_header + body)
    return header + "".join(blocks) + "\n\nReturn the JSON object now."


def build_correction_prompt(error: str) -> str:
    return (
        "\n\nYour previous response could not be used: "
        f"{error}. Return ONLY a valid JSON object matching the required shape. "
        "Do not include code fences or explanations."
    )
