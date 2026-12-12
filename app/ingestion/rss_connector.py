"""RSS/Atom connector built on feedparser."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import feedparser

from app.core.exceptions import ParseError
from app.core.logging import get_logger
from app.ingestion.base import BaseConnector
from app.ingestion.html_extract import extract_article
from app.models.article import Article
from app.processing.text_cleaner import normalize_title, strip_html

logger = get_logger(__name__)


def _entry_datetime(entry: Any) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key) if hasattr(entry, "get") else None
        if value:
            try:
                return datetime(*value[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
    return None


def _entry_html(entry: Any) -> str:
    content = entry.get("content") if hasattr(entry, "get") else None
    if content:
        try:
            return content[0].get("value", "") or ""
        except (IndexError, AttributeError):
            pass
    return entry.get("summary", "") or entry.get("description", "") or ""


class RSSConnector(BaseConnector):
    """Parses RSS 2.0 and Atom feeds into standardized articles."""

    feed_kind = "rss"

    async def fetch_raw(self) -> str:
        return await self.http.get_text(self.config.url)

    async def enrich(self, articles: list[Article]) -> list[Article]:
        """Fetch full article pages when the feed only carries a short summary."""
        if not self.config.fetch_full_text:
            return articles
        semaphore = asyncio.Semaphore(self.settings.ingestion_concurrency)

        async def enrich_one(article: Article) -> Article:
            try:
                async with semaphore:
                    html = await self.http.get_text(article.url)
                _, body, published_at = extract_article(html)
                if body and len(body) > len(article.clean_text):
                    return Article.create(
                        title=article.title,
                        url=article.url,
                        source_name=article.source_name,
                        clean_text=body,
                        published_at=article.published_at or published_at,
                        fetched_at=article.fetched_at,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.info(
                    "full_text_enrichment_skipped",
                    extra={"url": article.url, "error": str(exc)},
                )
            return article

        return list(await asyncio.gather(*(enrich_one(article) for article in articles)))

    def parse(self, raw: str) -> list[Article]:
        if not raw or not raw.strip():
            raise ParseError(f"empty feed payload from {self.config.name}")

        feed = feedparser.parse(raw)
        entries = list(getattr(feed, "entries", []) or [])
        if not entries:
            if getattr(feed, "bozo", False):
                raise ParseError(f"malformed {self.feed_kind} feed: {getattr(feed, 'bozo_exception', 'unknown')}")
            logger.info("feed_empty", extra={"source": self.config.name})
            return []

        articles: list[Article] = []
        for entry in entries[: self.max_items]:
            try:
                title = normalize_title(entry.get("title", "") or "")
                link = (entry.get("link", "") or "").strip()
                if not title:
                    raise ParseError("entry has no title")
                if not link:
                    raise ParseError("entry has no link")
                # Some feeds publish relative links; resolve them against the feed.
                link = urljoin(self.config.url, link)

                text = strip_html(_entry_html(entry))
                if not text:
                    raise ParseError("entry has no description/content")

                articles.append(
                    Article.create(
                        title=title,
                        url=link,
                        source_name=self.config.name,
                        clean_text=text,
                        published_at=_entry_datetime(entry),
                    )
                )
            except Exception as exc:  # noqa: BLE001 - one bad entry must not kill the feed
                logger.warning(
                    "feed_entry_rejected",
                    extra={"source": self.config.name, "error": str(exc)},
                )

        if not articles and getattr(feed, "bozo", False):
            raise ParseError(
                f"malformed {self.feed_kind} feed: "
                f"{getattr(feed, 'bozo_exception', 'unknown error')}"
            )
        return articles


class AtomConnector(RSSConnector):
    """Atom feeds share feedparser's normalized entry structure."""

    feed_kind = "atom"
