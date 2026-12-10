"""Central pipeline orchestrator: ingestion through persistent publication."""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings
from app.core.exceptions import PersistenceError, PipelineError
from app.core.logging import get_logger, log_event
from app.core.metrics import METRICS
from app.database.repository import EditionRepository
from app.digest.publisher import DigestPublisher
from app.ingestion.base import SourceConfig
from app.ingestion.http import HttpClient
from app.ingestion.orchestrator import IngestionOrchestrator
from app.intelligence.extractor import ExtractionEngine
from app.intelligence.llm_provider import LLMProvider, build_provider
from app.intelligence.ranking import RankedCandidate, RankingEngine
from app.intelligence.relevance import relevance_score
from app.intelligence.verifier import VerificationEngine
from app.models.edition import GenerationStatistics, SourceStats
from app.models.extraction import RelevanceVerdict
from app.models.story import StoryCluster
from app.pipeline.stages import (
    build_clusters,
    build_edition,
    process_articles,
)
from app.processing.text_cleaner import truncate_text

logger = get_logger(__name__)


@dataclass
class PipelineRunSummary:
    edition_id: str
    status: str
    generated_at: datetime
    items_fetched: int
    items_parsed: int
    duplicates_merged: int
    total_clusters: int
    stories_extracted: int
    stories_published: int
    stories_requiring_review: int
    duration_seconds: float
    statistics: GenerationStatistics
    markdown_path: str
    json_path: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "edition_id": self.edition_id,
            "status": self.status,
            "generated_at": self.generated_at.isoformat(),
            "items_fetched": self.items_fetched,
            "items_parsed": self.items_parsed,
            "duplicates_merged": self.duplicates_merged,
            "total_clusters": self.total_clusters,
            "stories_extracted": self.stories_extracted,
            "stories_published": self.stories_published,
            "stories_requiring_review": self.stories_requiring_review,
            "duration_seconds": round(self.duration_seconds, 3),
            "statistics": self.statistics.model_dump(mode="json"),
            "markdown_path": self.markdown_path,
            "json_path": self.json_path,
            "warnings": self.warnings,
        }


class NewsPipeline:
    """Runs the complete news intelligence pipeline as one operation."""

    def __init__(
        self,
        settings: Settings,
        *,
        provider: LLMProvider | None = None,
        repository: EditionRepository | None = None,
        http: HttpClient | None = None,
        sources: list[SourceConfig] | None = None,
        output_dir: Path | str | None = None,
    ) -> None:
        self.settings = settings
        self.provider = provider or build_provider(settings)
        self.repository = repository or EditionRepository(settings.database_url)
        self._http = http
        self._sources = sources
        self.output_dir = Path(output_dir) if output_dir else settings.output_dir
        self._lock = asyncio.Lock()

    async def run(self, *, articles_override: list | None = None) -> PipelineRunSummary:
        async with self._lock:
            try:
                summary = await self._run(articles_override)
            except Exception:
                METRICS.record_pipeline_failure()
                raise
            METRICS.record_pipeline(summary)
            return summary

    async def _run(self, articles_override: list | None) -> PipelineRunSummary:
        started = time.perf_counter()
        statistics = GenerationStatistics()
        warnings: list[str] = []

        self.repository.init_db()
        log_event(logger, "pipeline_started")

        # --- Stage 1-2: ingestion or supplied articles -------------------
        if articles_override is not None:
            articles = list(articles_override)
            statistics.items_fetched = len(articles)
        else:
            ingestion = IngestionOrchestrator(
                self.settings, http=self._http, sources=self._sources
            )
            outcome = await ingestion.run()
            articles = outcome.articles
            statistics.items_fetched = outcome.items_fetched
            statistics.items_rejected = outcome.items_rejected
            statistics.per_source = {
                result.source_name: SourceStats(
                    source_name=result.source_name,
                    source_type=result.source_type,
                    status=(
                        "failed"
                        if result.errors and not result.articles
                        else "empty"
                        if not result.articles
                        else "success"
                    ),
                    items_fetched=result.items_fetched,
                    items_parsed=len(result.articles),
                    items_rejected=result.items_rejected,
                    error="; ".join(result.errors) or None,
                    duration_seconds=round(result.duration_seconds, 3),
                )
                for result in outcome.results
            }
            warnings.extend(outcome.errors)
            if not articles:
                warnings.append("No articles were fetched from any source.")

        # --- Stage 3-7: cleaning, validation, canonicalization -----------
        processed = process_articles(articles, self.settings)
        statistics.items_parsed = len(processed.articles)
        statistics.items_rejected += processed.rejected

        # --- Stage 8-9: deduplication and clustering ---------------------
        clustered = build_clusters(processed.articles, self.settings)
        clusters: list[StoryCluster] = clustered.clusters
        statistics.duplicates_merged = clustered.duplicates_merged
        statistics.unique_clusters = len(clusters)

        # --- Stage 10-12: structured extraction --------------------------
        engine = ExtractionEngine(self.provider, self.settings)
        semaphore = asyncio.Semaphore(self.settings.llm_concurrency)

        async def extract_one(cluster: StoryCluster):
            async with semaphore:
                return await engine.extract(cluster)

        outcomes = list(await asyncio.gather(*(extract_one(cluster) for cluster in clusters)))
        for outcome in outcomes:
            if outcome.error:
                message = (
                    f"extraction failed for cluster {outcome.cluster.cluster_id}: "
                    f"{outcome.error}"
                )
                statistics.stage_failures.append(message)
                warnings.append(message)

        llm_stats = engine.statistics()
        statistics.llm_requests = int(llm_stats["llm_requests"])
        statistics.llm_failures = int(llm_stats["llm_failures"])
        statistics.llm_tokens_input = llm_stats["llm_tokens_input"]  # type: ignore[assignment]
        statistics.llm_tokens_output = llm_stats["llm_tokens_output"]  # type: ignore[assignment]
        statistics.llm_tokens_total = llm_stats["llm_tokens_total"]  # type: ignore[assignment]
        statistics.llm_cost_estimate = llm_stats["llm_cost_estimate"]  # type: ignore[assignment]
        statistics.llm_usage_available = bool(llm_stats["llm_usage_available"])
        statistics.retries = int(llm_stats["retries"])

        if clusters and engine.requests > 0 and engine.failures == engine.requests:
            raise PipelineError(
                "all LLM extraction attempts failed; refusing to publish an incomplete edition",
                llm_requests=engine.requests,
                llm_failures=engine.failures,
            )

        relevant_outcomes = [
            outcome
            for outcome in outcomes
            if outcome.story is not None and outcome.relevance is RelevanceVerdict.RELEVANT
        ]
        statistics.stories_extracted = len(relevant_outcomes)

        # --- Stage 13-15: verification, filtering, ranking ---------------
        verifier = VerificationEngine()
        ranker = RankingEngine(self.settings)
        candidates: list[RankedCandidate] = []
        filtered_low_relevance = 0
        for outcome in relevant_outcomes:
            assert outcome.story is not None
            story = outcome.story
            relevance = relevance_score(
                story.headline,
                truncate_text(outcome.cluster.primary_article.clean_text, 2000),
                str(story.category),
            )
            if relevance < self.settings.relevance_threshold:
                filtered_low_relevance += 1
                continue
            verification = verifier.verify(story, outcome.cluster)
            candidates.append(ranker.rank(story, outcome.cluster, verification, relevance))

        ordered = ranker.order(candidates)
        selected = ordered[: self.settings.max_digest_stories]
        statistics.stories_filtered = filtered_low_relevance + (len(ordered) - len(selected))

        status_counts = Counter(str(candidate.verification.status) for candidate in selected)
        statistics.stories_verified = status_counts.get("verified", 0)
        statistics.stories_partially_verified = status_counts.get("partially_verified", 0)
        statistics.stories_unverified = status_counts.get("unverified", 0)
        statistics.stories_conflicting = status_counts.get("conflicting", 0)
        statistics.stories_flagged_for_review = sum(
            1 for candidate in selected if candidate.verification.needs_review
        )
        statistics.items_published = len(selected)

        # --- Stage 16-19: edition generation and validation --------------
        # Freeze warning details before the edition is serialized so the stored
        # edition and the API run summary report the same diagnostics.
        statistics.errors = list(dict.fromkeys(warnings))
        statistics.duration_seconds = round(time.perf_counter() - started, 3)
        now = datetime.now(timezone.utc)
        edition = build_edition(selected, statistics, now=now)
        publisher = DigestPublisher(self.output_dir)
        try:
            artifacts = publisher.prepare(edition)
            publisher.write_archive(artifacts)
        except Exception as exc:  # noqa: BLE001
            raise PipelineError(f"digest generation failed: {exc}") from exc

        # --- Stage 20: persistence ---------------------------------------
        # Persist before replacing the "latest" files so a failed publish never
        # leaves the public output pointing at an edition the database rejected.
        try:
            self.repository.save_edition(edition, artifacts.markdown)
        except PersistenceError as exc:
            raise PipelineError(f"edition could not be persisted: {exc}") from exc

        try:
            publisher.write_latest(artifacts)
        except Exception as exc:  # noqa: BLE001
            raise PipelineError(f"latest digest output could not be written: {exc}") from exc

        duration = time.perf_counter() - started
        status = "completed" if selected else "completed_empty"
        summary = PipelineRunSummary(
            edition_id=edition.edition_id,
            status=status,
            generated_at=edition.generated_at,
            items_fetched=statistics.items_fetched,
            items_parsed=statistics.items_parsed,
            duplicates_merged=statistics.duplicates_merged,
            total_clusters=statistics.unique_clusters,
            stories_extracted=statistics.stories_extracted,
            stories_published=statistics.items_published,
            stories_requiring_review=statistics.stories_flagged_for_review,
            duration_seconds=duration,
            statistics=statistics,
            markdown_path=str(artifacts.markdown_path),
            json_path=str(artifacts.json_path),
            warnings=list(dict.fromkeys(warnings)),
        )
        log_event(
            logger,
            "pipeline_completed",
            status=status,
            edition_id=edition.edition_id,
            published=statistics.items_published,
            duration_seconds=round(duration, 3),
        )
        return summary

    async def aclose(self) -> None:
        await self.provider.aclose()
