"""Typed pipeline stages with explicit inputs and outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from app.core.config import Settings
from app.intelligence.ranking import RankedCandidate, RankingEngine
from app.intelligence.relevance import relevance_score
from app.intelligence.verifier import VerificationEngine, VerificationReport
from app.models.article import Article
from app.models.edition import (
    CategorySection,
    Edition,
    EditionStory,
    GenerationStatistics,
)
from app.models.extraction import CATEGORY_TITLES, Category
from app.models.story import StoryCluster
from app.processing.deduplicator import DedupConfig, cluster_articles


@dataclass
class ProcessResult:
    articles: list[Article] = field(default_factory=list)
    rejected: int = 0


@dataclass
class ClusterResult:
    clusters: list[StoryCluster] = field(default_factory=list)
    duplicates_merged: int = 0


@dataclass
class EvaluationResult:
    candidates: list[RankedCandidate] = field(default_factory=list)
    filtered_out: int = 0
    status_counts: dict[str, int] = field(default_factory=dict)
    review_flagged: int = 0


def process_articles(articles: list[Article], settings: Settings) -> ProcessResult:
    """Re-validate and normalize every article before deduplication."""
    valid: list[Article] = []
    rejected = 0
    for article in articles:
        try:
            rebuilt = Article.create(
                title=article.title,
                url=article.url,
                source_name=article.source_name,
                clean_text=article.clean_text,
                published_at=article.published_at,
                fetched_at=article.fetched_at,
            )
            if len(rebuilt.clean_text) < settings.min_article_chars:
                rejected += 1
                continue
            valid.append(rebuilt)
        except Exception:  # noqa: BLE001 - malformed records are counted, never crash the run
            rejected += 1
    return ProcessResult(articles=valid, rejected=rejected)


def build_clusters(articles: list[Article], settings: Settings) -> ClusterResult:
    config = DedupConfig(
        title_threshold=settings.title_similarity_threshold,
        text_threshold=settings.text_similarity_threshold,
    )
    clusters = cluster_articles(articles, config)
    return ClusterResult(
        clusters=clusters,
        duplicates_merged=max(len(articles) - len(clusters), 0),
    )


def evaluate_story(
    cluster: StoryCluster,
    story,
    verification: VerificationReport,
    relevance: float,
    ranker: RankingEngine,
) -> RankedCandidate:
    return ranker.rank(
        story=verification.story,
        cluster=cluster,
        verification=verification,
        relevance=relevance,
    )


def evaluate_clusters(
    outcome_pairs: list[tuple[StoryCluster, object]],
    settings: Settings,
    verifier: VerificationEngine | None = None,
    ranker: RankingEngine | None = None,
) -> EvaluationResult:
    """Verify, relevance-filter and rank stories extracted from clusters."""
    verifier = verifier or VerificationEngine()
    ranker = ranker or RankingEngine(settings)
    result = EvaluationResult(status_counts={})

    for cluster, story in outcome_pairs:
        if story is None:
            continue
        relevance = relevance_score(
            getattr(story, "headline", ""),
            cluster.primary_article.clean_text[:2000],
            getattr(story, "category", None),
        )
        if relevance < settings.relevance_threshold:
            result.filtered_out += 1
            continue
        verification = verifier.verify(story, cluster)  # type: ignore[arg-type]
        result.candidates.append(ranker.rank(story, cluster, verification, relevance))  # type: ignore[arg-type]
        key = str(verification.status)
        result.status_counts[key] = result.status_counts.get(key, 0) + 1
        if verification.needs_review:
            result.review_flagged += 1

    result.candidates = ranker.order(result.candidates)
    return result


def build_introduction(stories: list[EditionStory], statistics: GenerationStatistics) -> str:
    if not stories:
        return (
            "No eligible stories were published in this edition. The pipeline completed "
            "without fabricating coverage; review the run statistics for source and "
            "extraction outcomes."
        )
    counts: dict[str, int] = {}
    for story in stories:
        counts[str(story.category)] = counts.get(str(story.category), 0) + 1
    breakdown = ", ".join(
        f"{count} {CATEGORY_TITLES[Category(category)].lower()}" for category, count in counts.items()
    )
    leaders = " · ".join(story.headline for story in stories[:3])
    review_note = (
        f" {statistics.stories_flagged_for_review} item(s) are flagged for review."
        if statistics.stories_flagged_for_review
        else ""
    )
    return (
        f"This edition covers {len(stories)} verified developments ({breakdown}) drawn "
        f"from {statistics.items_parsed} collected articles after merging "
        f"{statistics.duplicates_merged} duplicate(s). Leading items: {leaders}.{review_note}"
    )


def build_closing(statistics: GenerationStatistics) -> str:
    return (
        f"Automated grounding confirmed {statistics.stories_verified} of "
        f"{statistics.stories_extracted} extracted stories end to end. Every published item "
        f"links to the original reporting it was derived from; claims that could not be "
        f"matched to source text remain explicitly marked for review rather than being "
        f"presented as confirmed facts."
    )


def build_edition(
    selected: list[RankedCandidate],
    statistics: GenerationStatistics,
    *,
    now: datetime | None = None,
) -> Edition:
    now = now or datetime.now(timezone.utc)
    edition_stories: list[EditionStory] = []
    for candidate in selected:
        story = candidate.verification.story
        edition_stories.append(
            EditionStory(
                story_id=candidate.cluster.cluster_id,
                category=Category(str(story.category)),
                headline=story.headline,
                payload=story,
                # Every collected source for this event is preserved, not just the
                # URLs the extraction happened to cite.
                source_urls=list(
                    dict.fromkeys(candidate.cluster.source_urls + story.source_urls)
                ),
                source_names=candidate.cluster.source_names,
                verification_status=candidate.verification.status,
                confidence=candidate.verification.confidence,
                needs_review=candidate.verification.needs_review,
                review_reason=candidate.verification.review_reason,
                ranking=candidate.score,
                claims=candidate.verification.claims,
                published_at=candidate.cluster.published_at,
            )
        )

    sections = [
        CategorySection(
            category=category,
            title=CATEGORY_TITLES[category],
            stories=[story for story in edition_stories if story.category is category],
        )
        for category in Category
    ]
    source_count = len({name for story in edition_stories for name in story.source_names})
    publication_date: date = now.date()
    return Edition.create(
        title=f"Technology & Startup Intelligence — {publication_date.isoformat()}",
        introduction=build_introduction(edition_stories, statistics),
        closing=build_closing(statistics),
        sections=sections,
        statistics=statistics,
        publication_date=publication_date,
        generated_at=now,
        source_count=source_count,
    )
