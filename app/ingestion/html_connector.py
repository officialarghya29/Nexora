"""HTML news/blog connector with per-source selectors and safe fallbacks."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.core.logging import get_logger
from app.ingestion.base import BaseConnector, ConnectorResult
from app.ingestion.html_extract import extract_article, extract_links
from app.models.article import Article

logger = get_logger(__name__)


class HTMLConnector(BaseConnector):
    """Fetches a listing page, then each article page, returning clean articles."""

    async def fetch_raw(self) -> Any:
        return await self.http.get_text(self.config.url)

    def parse(self, raw: Any) -> list[Article]:
        """Synchronous parse of a listing page is not meaningful without page fetches."""
        return []

    async def fetch(self) -> ConnectorResult:
        started = time.perf_counter()
        result = ConnectorResult(source_name=self.config.name, source_type=self.config.type)
        try:
            listing_html = await self.fetch_raw()
        except Exception as exc:  # noqa: BLE001 - isolated source failure
            result.errors.append(str(exc))
            result.duration_seconds = time.perf_counter() - started
            logger.error("html_listing_failed", extra={"source": self.config.name, "error": str(exc)})
            return result

        links = extract_links(
            listing_html,
            self.config.url,
            list_selector=self.config.list_selector,
            link_pattern=self.config.link_pattern,
            limit=self.config.max_items,
        )
        result.items_fetched = len(links)
        if not links:
            result.errors.append("no article links found on listing page")
            result.duration_seconds = time.perf_counter() - started
            return result

        semaphore = asyncio.Semaphore(self.settings.ingestion_concurrency)

        async def load(link: str) -> Article | None:
            async with semaphore:
                try:
                    html = await self.http.get_text(link)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("html_article_fetch_failed", extra={"url": link, "error": str(exc)})
                    return None
            try:
                title, body, published_at = extract_article(
                    html,
                    title_selector=self.config.title_selector,
                    content_selector=self.config.content_selector,
                    date_selector=self.config.date_selector,
                )
                if not title or not body:
                    raise ValueError("missing title or body")
                return Article.create(
                    title=title,
                    url=link,
                    source_name=self.config.name,
                    clean_text=body,
                    published_at=published_at,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("html_article_parse_failed", extra={"url": link, "error": str(exc)})
                return None

        articles = await asyncio.gather(*(load(link) for link in links))
        parsed = [article for article in articles if article is not None]
        result.items_rejected += len(links) - len(parsed)

        try:
            valid, rejected = self.validate(self.normalize(parsed))
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"normalization failed: {exc}")
            result.duration_seconds = time.perf_counter() - started
            return result

        result.articles = valid
        result.items_rejected += rejected
        result.duration_seconds = time.perf_counter() - started
        logger.info(
            "html_source_completed",
            extra={
                "source": self.config.name,
                "links": len(links),
                "valid": len(valid),
                "rejected": result.items_rejected,
                "duration_seconds": round(result.duration_seconds, 3),
            },
        )
        return result
