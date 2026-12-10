"""Shared HTML article extraction helpers.

Used by the HTML connector. Selectors are source-specific with safe fallbacks,
because no two news sites share one structure.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.processing.text_cleaner import normalize_title, strip_html

_DATE_META_KEYS = (
    ("property", "article:published_time"),
    ("property", "og:published_time"),
    ("name", "pubdate"),
    ("name", "publish-date"),
    ("name", "publish_date"),
    ("name", "date"),
    ("itemprop", "datePublished"),
)

_CONTENT_SELECTORS = (
    "article",
    "main",
    "[itemprop=articleBody]",
    ".article-body",
    ".article__body",
    ".post-content",
    ".entry-content",
    ".story-body",
    ".content",
)

MIN_ARTICLE_CHARS = 40


def extract_links(
    html: str,
    base_url: str,
    *,
    list_selector: str | None = None,
    link_pattern: str | None = None,
    limit: int = 25,
) -> list[str]:
    """Collect candidate article URLs from a listing page, resolving relatives."""
    soup = BeautifulSoup(html, "lxml")
    anchors = soup.select(list_selector) if list_selector else soup.find_all("a", href=True)
    pattern = re.compile(link_pattern) if link_pattern else None

    links: list[str] = []
    for anchor in anchors:
        href = anchor.get("href") if hasattr(anchor, "get") else None
        if not href:
            continue
        absolute = urljoin(base_url, href.strip())
        if not absolute.startswith(("http://", "https://")):
            continue
        if pattern and not pattern.search(absolute):
            continue
        if absolute.split("#")[0] in {item.split("#")[0] for item in links}:
            continue
        links.append(absolute.split("#")[0])
        if len(links) >= limit:
            break
    return links


def _parse_date_value(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d %B %Y", "%B %d, %Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _date_from_json_ld(soup: BeautifulSoup) -> datetime | None:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            payload = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = [payload]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                if item.get("datePublished"):
                    parsed = _parse_date_value(str(item["datePublished"]))
                    if parsed:
                        return parsed
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return None


def extract_published_at(soup: BeautifulSoup, date_selector: str | None = None) -> datetime | None:
    if date_selector:
        element = soup.select_one(date_selector)
        if element is not None:
            parsed = _parse_date_value(element.get("datetime") or element.get_text(strip=True))
            if parsed:
                return parsed

    for attr, key in _DATE_META_KEYS:
        meta = soup.find("meta", attrs={attr: key})
        if meta and meta.get("content"):
            parsed = _parse_date_value(meta["content"])
            if parsed:
                return parsed

    for tag in soup.find_all("time"):
        parsed = _parse_date_value(tag.get("datetime") or tag.get_text(strip=True))
        if parsed:
            return parsed

    return _date_from_json_ld(soup)


def extract_article(
    html: str,
    *,
    title_selector: str | None = None,
    content_selector: str | None = None,
    date_selector: str | None = None,
) -> tuple[str, str, datetime | None]:
    """Extract (title, body, published_at) from one article page."""
    soup = BeautifulSoup(html, "lxml")

    title = ""
    if title_selector:
        element = soup.select_one(title_selector)
        if element is not None:
            title = normalize_title(element.get_text(" ", strip=True))
    if not title:
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if og_title and og_title.get("content"):
            title = normalize_title(og_title["content"])
    if not title:
        heading = soup.find("h1")
        if heading is not None:
            title = normalize_title(heading.get_text(" ", strip=True))
    if not title and soup.title is not None:
        title = normalize_title(soup.title.get_text(" ", strip=True))

    container = None
    if content_selector:
        container = soup.select_one(content_selector)
    if container is None:
        for selector in _CONTENT_SELECTORS:
            candidate = soup.select_one(selector)
            if candidate is not None and len(candidate.get_text(" ", strip=True)) >= MIN_ARTICLE_CHARS:
                container = candidate
                break
    body = strip_html(str(container)) if container is not None else strip_html(str(soup))

    published_at = extract_published_at(soup, date_selector)
    return title, body, published_at
