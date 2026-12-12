"""Connector tests against saved fixtures and mocked HTTP."""

from __future__ import annotations

import json
from datetime import timezone

import httpx
import pytest
import respx

from app.core.exceptions import SourceConfigError
from app.ingestion.base import SourceConfig
from app.ingestion.html_connector import HTMLConnector
from app.ingestion.http import HttpClient
from app.ingestion.orchestrator import IngestionOrchestrator
from app.ingestion.rss_connector import AtomConnector, RSSConnector
from app.ingestion.source_registry import load_sources
from tests.conftest import fixture_text

FEED_URL = "https://feeds.example.com/tech.xml"
ATOM_URL = "https://feeds.example.com/atom.xml"


def _rss_config(url: str = FEED_URL, name: str = "TechCrunch Startups") -> SourceConfig:
    return SourceConfig(name=name, type="rss", url=url, max_items=10)


@respx.mock
async def test_rss_connector_returns_standardized_articles(settings):
    respx.get(FEED_URL).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/techcrunch.xml"))
    )
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
    finally:
        await http.aclose()

    assert result.items_fetched == 4
    assert len(result.articles) == 4
    article = result.articles[0]
    assert article.source_name == "TechCrunch Startups"
    assert article.title.startswith("NovaAI raises")
    assert "utm_source" not in article.canonical_url
    assert article.url.startswith("https://techcrunch.com/")
    assert article.published_at is not None
    assert article.published_at.tzinfo == timezone.utc
    assert "customer support automation" in article.clean_text
    assert "<p>" not in article.clean_text


@respx.mock
async def test_global_max_articles_cap_overrides_source_limit(settings):
    settings = settings.model_copy(update={"max_articles_per_source": 1})
    respx.get(FEED_URL).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/techcrunch.xml"))
    )
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
    finally:
        await http.aclose()

    assert result.items_fetched == 1
    assert len(result.articles) == 1


@respx.mock
async def test_rss_relative_link_is_resolved_against_feed_url(settings):
    feed = """<?xml version="1.0"?><rss version="2.0"><channel><title>Feed</title>
      <item><title>NovaAI raises $12M Series A</title>
      <link>/story/novaai</link>
      <pubDate>Mon, 08 Dec 2026 09:00:00 GMT</pubDate>
      <description>NovaAI, an enterprise AI startup, has raised $12 million in Series A
      funding led by Vertex Ventures to expand its platform and hire engineers in Europe.
      </description></item>
    </channel></rss>"""
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, text=feed))
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
    finally:
        await http.aclose()

    assert len(result.articles) == 1
    assert result.articles[0].url == "https://feeds.example.com/story/novaai"


@respx.mock
async def test_atom_connector_parses_atom_feed(settings):
    respx.get(ATOM_URL).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/atom.xml"))
    )
    http = HttpClient(settings)
    config = SourceConfig(name="PulseGrid News", type="atom", url=ATOM_URL)
    try:
        result = await AtomConnector(config, http, settings).fetch()
    finally:
        await http.aclose()

    assert len(result.articles) == 1
    article = result.articles[0]
    assert "PulseGrid" in article.title
    assert article.published_at is not None
    assert "grid management software" in article.clean_text


@respx.mock
async def test_rss_full_text_enrichment_replaces_short_summaries(settings):
    feed = """<?xml version="1.0"?><rss version="2.0"><channel><title>Feed</title>
      <item><title>NovaAI raises $12M Series A</title>
      <link>https://example.com/story</link>
      <pubDate>Mon, 08 Dec 2026 09:00:00 GMT</pubDate>
      <description>Short summary.</description></item>
    </channel></rss>"""
    article_html = (
        "<html><head><title>Story</title></head><body><article>"
        "<h1>NovaAI raises $12M Series A</h1>"
        "<p>NovaAI, an enterprise AI startup, has raised $12 million in Series A funding led by "
        "Vertex Ventures. The company will use the capital to expand its engineering team and "
        "open an office in Austin, Texas.</p>"
        "</article></body></html>"
    )
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, text=feed))
    respx.get("https://example.com/story").mock(
        return_value=httpx.Response(200, text=article_html)
    )
    config = SourceConfig(
        name="Full Text Feed", type="rss", url=FEED_URL, fetch_full_text=True
    )
    http = HttpClient(settings)
    try:
        result = await RSSConnector(config, http, settings).fetch()
    finally:
        await http.aclose()

    assert len(result.articles) == 1
    assert "expand its engineering team" in result.articles[0].clean_text
    assert len(result.articles[0].clean_text) > 120


@respx.mock
async def test_malformed_feed_is_reported_without_crashing(settings):
    respx.get(FEED_URL).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/malformed.xml"))
    )
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
    finally:
        await http.aclose()

    assert result.articles == []
    assert result.errors


@respx.mock
async def test_empty_feed_returns_no_articles_but_no_error(settings):
    empty_feed = '<?xml version="1.0"?><rss version="2.0"><channel><title>Empty</title></channel></rss>'
    respx.get(FEED_URL).mock(return_value=httpx.Response(200, text=empty_feed))
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
    finally:
        await http.aclose()

    assert result.articles == []
    assert result.errors == []


@respx.mock
async def test_http_error_is_isolated_per_source(settings):
    respx.get(FEED_URL).mock(return_value=httpx.Response(503, text="unavailable"))
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
    finally:
        await http.aclose()

    assert result.articles == []
    assert any("503" in error for error in result.errors)


@respx.mock
async def test_http_retry_with_exponential_backoff(settings):
    settings = settings.model_copy(update={"http_retries": 1, "http_backoff_base": 0.01})
    route = respx.get(FEED_URL).mock(
        side_effect=[
            httpx.Response(503, text="try again"),
            httpx.Response(200, text=fixture_text("rss/techcrunch.xml")),
        ]
    )
    http = HttpClient(settings)
    try:
        result = await RSSConnector(_rss_config(), http, settings).fetch()
        assert http.retry_count == 1
    finally:
        await http.aclose()

    assert route.call_count == 2
    assert len(result.articles) == 4


@respx.mock
async def test_html_connector_extracts_clean_articles(settings):
    listing_url = "https://example.com/news/"
    respx.get(listing_url).mock(
        return_value=httpx.Response(200, text=fixture_text("html/listing.html"))
    )
    respx.get("https://example.com/news/novaai-series-a").mock(
        return_value=httpx.Response(200, text=fixture_text("html/article_novaai.html"))
    )
    respx.get("https://example.com/news/helio-robotics-cto").mock(
        return_value=httpx.Response(200, text=fixture_text("html/article_helio.html"))
    )
    respx.get("https://example.com/news/short-note").mock(
        return_value=httpx.Response(200, text=fixture_text("html/article_short.html"))
    )

    config = SourceConfig(
        name="Example News",
        type="html",
        url=listing_url,
        max_items=10,
        list_selector="main a[href]",
        link_pattern=r"/news/",
        content_selector="article",
    )
    http = HttpClient(settings)
    try:
        result = await HTMLConnector(config, http, settings).fetch()
    finally:
        await http.aclose()

    assert result.items_fetched == 3
    assert len(result.articles) == 2  # the short page is rejected
    assert result.items_rejected >= 1
    urls = {article.url for article in result.articles}
    assert "https://example.com/news/novaai-series-a" in urls
    assert "https://example.com/news/helio-robotics-cto" in urls

    nova = next(article for article in result.articles if "novaai" in article.url)
    assert "$12 million" in nova.clean_text
    assert "Advertisement" not in nova.clean_text
    assert "Subscribe" not in nova.clean_text
    assert nova.published_at is not None

    helio = next(article for article in result.articles if "helio" in article.url)
    assert helio.published_at is not None
    assert helio.published_at.year == 2026


@respx.mock
async def test_html_listing_with_no_links_reports_error(settings):
    respx.get("https://example.com/news/").mock(
        return_value=httpx.Response(200, text="<html><body><p>Nothing here</p></body></html>")
    )
    config = SourceConfig(
        name="Empty Listing",
        type="html",
        url="https://example.com/news/",
        list_selector="main a[href]",
    )
    http = HttpClient(settings)
    try:
        result = await HTMLConnector(config, http, settings).fetch()
    finally:
        await http.aclose()

    assert result.articles == []
    assert "no article links" in " ".join(result.errors)


@respx.mock
async def test_orchestrator_tolerates_partial_source_failure(settings):
    good = SourceConfig(name="Good Feed", type="rss", url=FEED_URL)
    bad = SourceConfig(name="Bad Feed", type="rss", url="https://feeds.example.com/bad.xml")
    respx.get(FEED_URL).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/techcrunch.xml"))
    )
    respx.get("https://feeds.example.com/bad.xml").mock(
        return_value=httpx.Response(500, text="error")
    )

    outcome = await IngestionOrchestrator(settings, sources=[good, bad]).run()

    assert len(outcome.articles) == 4
    assert len(outcome.results) == 2
    failed = next(result for result in outcome.results if result.source_name == "Bad Feed")
    succeeded = next(result for result in outcome.results if result.source_name == "Good Feed")
    assert failed.articles == [] and failed.errors
    assert len(succeeded.articles) == 4
    assert outcome.errors


async def test_orchestrator_rejects_missing_source_config(tmp_path, settings):
    with pytest.raises(SourceConfigError):
        load_sources(tmp_path / "missing.json")


def test_source_registry_rejects_duplicate_names(tmp_path):
    config = tmp_path / "sources.json"
    config.write_text(
        json.dumps(
            {
                "sources": [
                    {"name": "Same", "type": "rss", "url": "https://example.com/a.xml"},
                    {"name": "Same", "type": "rss", "url": "https://example.com/b.xml"},
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(SourceConfigError, match="unique"):
        load_sources(config)


@respx.mock
async def test_http_get_bytes_preserves_binary_payload(settings):
    url = "https://example.com/image.png"
    payload = b"\x89PNG\r\n\x1a\n\x00\xff"
    respx.get(url).mock(return_value=httpx.Response(200, content=payload))
    http = HttpClient(settings)
    try:
        assert await http.get_bytes(url) == payload
    finally:
        await http.aclose()
