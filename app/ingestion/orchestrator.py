"""Runs every configured connector independently and aggregates articles."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import Settings
from app.core.logging import get_logger
from app.ingestion.base import BaseConnector, ConnectorResult, SourceConfig
from app.ingestion.html_connector import HTMLConnector
from app.ingestion.http import HttpClient
from app.ingestion.rss_connector import AtomConnector, RSSConnector
from app.ingestion.source_registry import load_sources
from app.models.article import Article

logger = get_logger(__name__)


def build_connector(config: SourceConfig, http: HttpClient, settings: Settings) -> BaseConnector:
    if config.type == "rss":
        return RSSConnector(config, http, settings)
    if config.type == "atom":
        return AtomConnector(config, http, settings)
    if config.type == "html":
        return HTMLConnector(config, http, settings)
    raise ValueError(f"unsupported source type: {config.type}")


@dataclass
class IngestionOutcome:
    articles: list[Article] = field(default_factory=list)
    results: list[ConnectorResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def items_fetched(self) -> int:
        return sum(result.items_fetched for result in self.results)

    @property
    def items_rejected(self) -> int:
        return sum(result.items_rejected for result in self.results)


class IngestionOrchestrator:
    """Fetches all sources concurrently; one failure never stops the others."""

    def __init__(
        self,
        settings: Settings,
        http: HttpClient | None = None,
        sources: list[SourceConfig] | None = None,
    ) -> None:
        self.settings = settings
        self._http = http
        self._sources = sources

    async def run(self, sources: list[SourceConfig] | None = None) -> IngestionOutcome:
        configured = sources or self._sources or load_sources(self.settings.sources_file)
        http = self._http or HttpClient(self.settings)
        owns_http = self._http is None
        semaphore = asyncio.Semaphore(self.settings.ingestion_concurrency)
        outcome = IngestionOutcome()

        async def run_one(config: SourceConfig) -> ConnectorResult:
            async with semaphore:
                connector = build_connector(config, http, self.settings)
                try:
                    return await connector.fetch()
                except Exception as exc:  # noqa: BLE001 - defensive isolation
                    logger.exception(
                        "connector_crashed", extra={"source": config.name, "error": str(exc)}
                    )
                    return ConnectorResult(
                        source_name=config.name,
                        source_type=config.type,
                        errors=[f"connector crashed: {exc}"],
                    )

        try:
            results = await asyncio.gather(*(run_one(source) for source in configured))
        finally:
            if owns_http:
                await http.aclose()

        for result in results:
            outcome.results.append(result)
            outcome.articles.extend(result.articles)
            for error in result.errors:
                outcome.errors.append(f"{result.source_name}: {error}")

        logger.info(
            "ingestion_completed",
            extra={
                "sources": len(configured),
                "articles": len(outcome.articles),
                "errors": len(outcome.errors),
            },
        )
        return outcome
