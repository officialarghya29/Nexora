"""Shared fixtures and factories for the test suite."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.core.config import Settings
from app.models.article import Article
from app.models.edition import (
    CategorySection,
    Edition,
    EditionStory,
    GenerationStatistics,
    RankingScore,
)
from app.models.extraction import CATEGORY_TITLES, Category, FundraisingStory
from app.models.story import StoryCluster
from app.models.verification import VerificationStatus
from app.processing.url_normalizer import canonicalize_url

FIXTURES = Path(__file__).parent / "fixtures"
DEFAULT_PUBLISHED = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

NOVA_TC_URL = "https://techcrunch.com/2026/12/08/novaai-raises-12m-series-a/?utm_source=rss&utm_medium=feed"
NOVA_VB_URL = "https://venturebeat.com/business/novaai-series-a/?utm_campaign=vb-daily&fbclid=tracking123"
HELIO_URL = "https://techcrunch.com/2026/12/09/helio-robotics-appoints-mira-chen-cto/"
LATTICE_URL = "https://techcrunch.com/2026/12/09/lattice-labs-hiring-25-engineers/"

NOVA_TEXT = (
    "NovaAI, a startup building an enterprise AI platform for customer support automation, "
    "has raised $12 million in Series A funding. The round was led by Vertex Ventures, with "
    "participation from BrightPath Capital. The company plans to use the capital to expand its "
    "engineering team and open an office in Austin. NovaAI was founded in 2023 and serves more "
    "than 40 enterprise customers, including several Fortune 500 companies."
)
HELIO_TEXT = (
    "Helio Robotics, a warehouse automation startup, has appointed Mira Chen as its chief "
    "technology officer. Chen previously served as vice president of engineering at Northstar "
    "Systems, where she led the robotics platform team. She will oversee Helio's engineering "
    "organisation and product roadmap as the company scales its autonomous forklift fleet."
)
LATTICE_TEXT = (
    "Lattice Labs, a Series B developer tooling company, is hiring 25 engineers across platform, "
    "infrastructure and machine learning roles. The company, which builds a developer platform "
    "for data pipelines, said the new roles will support its expansion into Europe. Lattice Labs "
    "currently employs around 120 people and plans to fill the positions over the next two quarters."
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        output_dir=tmp_path / "output",
        llm_provider="mock",
        llm_input_price_per_1k=None,
        llm_output_price_per_1k=None,
        http_retries=0,
        http_backoff_base=0.01,
        min_article_chars=120,
        max_digest_stories=25,
    )


def fixture_text(relative_path: str) -> str:
    return (FIXTURES / relative_path).read_text(encoding="utf-8")


def make_article(
    title: str = "NovaAI raises $12M Series A",
    url: str = NOVA_TC_URL,
    text: str = NOVA_TEXT,
    source_name: str = "Test Source",
    published_at: datetime | None = DEFAULT_PUBLISHED,
) -> Article:
    return Article.create(
        title=title,
        url=url,
        source_name=source_name,
        clean_text=text,
        published_at=published_at,
    )


def make_cluster(*articles: Article) -> StoryCluster:
    return StoryCluster.create(list(articles) or [make_article()])


def make_fundraising_story(
    source_urls: list[str] | None = None,
    *,
    amount: str = "$12M",
    summary: str = "NovaAI raised $12 million in Series A funding led by Vertex Ventures.",
) -> FundraisingStory:
    return FundraisingStory(
        category="fundraising",
        headline="NovaAI raises $12M Series A",
        summary=summary,
        source_urls=source_urls or [NOVA_TC_URL],
        company="NovaAI",
        round="Series A",
        amount=amount,
        investors=["Vertex Ventures", "BrightPath Capital"],
        confidence=0.9,
        needs_review=False,
    )


def make_edition(
    story: FundraisingStory | None = None,
    *,
    verification_status: VerificationStatus = VerificationStatus.VERIFIED,
    needs_review: bool = False,
) -> Edition:
    story = story or make_fundraising_story()
    article = make_article()
    cluster = StoryCluster.create([article])
    edition_story = EditionStory(
        story_id=cluster.cluster_id,
        category=Category(str(story.category)),
        headline=story.headline,
        payload=story,
        source_urls=story.source_urls,
        source_names=["TechCrunch Startups"],
        verification_status=verification_status,
        confidence=1.0 if verification_status is VerificationStatus.VERIFIED else 0.4,
        needs_review=needs_review,
        review_reason="Amount could not be confirmed." if needs_review else None,
        ranking=RankingScore(total=0.82, breakdown={"recency": 0.9}, explanation="test ranking"),
        claims=[],
        published_at=DEFAULT_PUBLISHED,
    )
    statistics = GenerationStatistics(
        items_parsed=1,
        duplicates_merged=0,
        unique_clusters=1,
        stories_extracted=1,
        stories_verified=1 if verification_status is VerificationStatus.VERIFIED else 0,
        items_published=1,
    )
    return Edition.create(
        title="Technology & Startup Intelligence — 2026-12-09",
        introduction="One verified funding story leads this edition.",
        closing="All items link to their original sources.",
        sections=[
            CategorySection(
                category=Category.FUNDRAISING,
                title=CATEGORY_TITLES[Category.FUNDRAISING],
                stories=[edition_story],
            )
        ],
        statistics=statistics,
        publication_date=DEFAULT_PUBLISHED.date(),
        generated_at=DEFAULT_PUBLISHED,
        source_count=1,
    )


def demo_llm_responses() -> dict:
    """Deterministic mock extraction responses keyed by text present in prompts."""
    return {
        "NovaAI": {
            "relevance": "relevant",
            "story": {
                "category": "fundraising",
                "headline": "NovaAI raises $12M Series A to expand its enterprise AI platform",
                "company": "NovaAI",
                "round": "Series A",
                "amount": "$12M",
                "investors": ["Vertex Ventures", "BrightPath Capital"],
                "summary": (
                    "NovaAI raised $12 million in Series A funding led by Vertex Ventures, "
                    "with participation from BrightPath Capital, to expand its engineering team."
                ),
                "source_urls": [NOVA_TC_URL],
                "confidence": 0.92,
            },
            "reason": None,
        },
        "Helio Robotics": {
            "relevance": "relevant",
            "story": {
                "category": "talent_leadership",
                "headline": "Helio Robotics appoints Mira Chen as chief technology officer",
                "person": "Mira Chen",
                "previous_role": "vice president of engineering at Northstar Systems",
                "new_role": "chief technology officer",
                "summary": (
                    "Mira Chen joined Helio Robotics as chief technology officer after leading "
                    "the robotics platform team at Northstar Systems."
                ),
                "source_urls": [HELIO_URL],
                "confidence": 0.9,
            },
            "reason": None,
        },
        "Lattice Labs": {
            "relevance": "relevant",
            "story": {
                "category": "startups_hiring",
                "headline": "Lattice Labs is hiring 25 engineers for its developer platform",
                "company": "Lattice Labs",
                "stage": "Series B",
                "notable_roles": ["platform engineer", "infrastructure engineer", "machine learning engineer"],
                "apply_or_source_url": LATTICE_URL,
                "summary": (
                    "Lattice Labs is hiring 25 engineers across platform, infrastructure and "
                    "machine learning roles to support its European expansion."
                ),
                "source_urls": [LATTICE_URL],
                "confidence": 0.88,
            },
            "reason": None,
        },
        "default": {"relevance": "irrelevant", "story": None, "reason": "not startup news"},
    }


def assert_canonical_equivalent(url_a: str, url_b: str) -> None:
    assert canonicalize_url(url_a) == canonicalize_url(url_b)
