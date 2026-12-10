"""End-to-end pipeline integration tests with mocked HTTP and mock LLM."""

from __future__ import annotations

import json

import httpx
import respx

from app.database.repository import EditionRepository
from app.ingestion.base import SourceConfig
from app.ingestion.rss_connector import RSSConnector
from app.intelligence.llm_provider import MockLLMProvider
from app.pipeline.orchestrator import NewsPipeline
from tests.conftest import demo_llm_responses, fixture_text

TC_FEED = "https://feeds.example.com/techcrunch.xml"
VB_FEED = "https://feeds.example.com/venturebeat.xml"
HTML_LISTING = "https://example.com/news/"


def load_rss_articles(settings, fixture: str, url: str, name: str):
    config = SourceConfig(name=name, type="rss", url=url, max_items=10)
    connector = RSSConnector(config, None, settings)  # type: ignore[arg-type]
    parsed = connector.parse(fixture_text(fixture))
    valid, _ = connector.validate(connector.normalize(parsed))
    return valid


def fixture_sources() -> list[SourceConfig]:
    return [
        SourceConfig(name="TechCrunch Startups", type="rss", url=TC_FEED, max_items=10),
        SourceConfig(name="VentureBeat", type="rss", url=VB_FEED, max_items=10),
        SourceConfig(
            name="Example News",
            type="html",
            url=HTML_LISTING,
            max_items=10,
            list_selector="main a[href]",
            link_pattern=r"/news/",
            content_selector="article",
        ),
    ]


def mock_all_http() -> None:
    respx.get(TC_FEED).mock(return_value=httpx.Response(200, text=fixture_text("rss/techcrunch.xml")))
    respx.get(VB_FEED).mock(return_value=httpx.Response(200, text=fixture_text("rss/venturebeat.xml")))
    respx.get(HTML_LISTING).mock(return_value=httpx.Response(200, text=fixture_text("html/listing.html")))
    respx.get("https://example.com/news/novaai-series-a").mock(
        return_value=httpx.Response(200, text=fixture_text("html/article_novaai.html"))
    )
    respx.get("https://example.com/news/helio-robotics-cto").mock(
        return_value=httpx.Response(200, text=fixture_text("html/article_helio.html"))
    )
    respx.get("https://example.com/news/short-note").mock(
        return_value=httpx.Response(200, text=fixture_text("html/article_short.html"))
    )


async def test_complete_pipeline_from_three_sources(settings):
    articles = load_rss_articles(settings, "rss/techcrunch.xml", TC_FEED, "TechCrunch Startups")
    articles += load_rss_articles(settings, "rss/venturebeat.xml", VB_FEED, "VentureBeat")
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings,
        provider=MockLLMProvider(demo_llm_responses()),
        repository=repository,
    )

    summary = await pipeline.run(articles_override=articles)

    assert summary.status == "completed"
    assert summary.items_fetched == 6
    assert summary.duplicates_merged == 1
    assert summary.total_clusters == 5
    assert summary.stories_extracted == 3
    assert summary.stories_published == 3
    assert summary.stories_requiring_review == 0
    assert summary.statistics.items_parsed == 6
    assert summary.statistics.llm_requests == 5
    assert summary.statistics.llm_failures == 0
    assert summary.statistics.llm_usage_available is False
    assert summary.statistics.llm_cost_estimate is None
    assert summary.statistics.items_published == 3

    from pathlib import Path

    assert Path(summary.markdown_path).exists()
    assert Path(summary.json_path).exists()
    payload = json.loads(Path(summary.json_path).read_text())
    assert set(payload["categories"]) == {"fundraising", "talent_leadership", "startups_hiring"}
    assert payload["total_stories"] == 3
    for stories in payload["categories"].values():
        for story in stories:
            assert story["source_urls"]
            assert all(url.startswith("https://") for url in story["source_urls"])

    latest = repository.get_latest()
    assert latest is not None
    assert latest.edition_id == summary.edition_id
    assert latest.total_stories == 3
    assert latest.generation_statistics.items_published == 3


@respx.mock
async def test_pipeline_with_live_style_connectors_and_dedup(settings):
    mock_all_http()
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings,
        provider=MockLLMProvider(demo_llm_responses()),
        repository=repository,
        sources=fixture_sources(),
    )

    summary = await pipeline.run()

    assert summary.status == "completed"
    assert summary.items_fetched == 9  # 4 + 2 feed items + 3 HTML links
    assert summary.statistics.items_parsed == 8  # short HTML page rejected
    assert summary.statistics.items_rejected == 1
    assert summary.duplicates_merged == 3  # NovaAI x3, Helio x2
    assert summary.total_clusters == 5
    assert summary.stories_published == 3
    assert summary.statistics.per_source["TechCrunch Startups"].status == "success"
    assert summary.statistics.per_source["Example News"].items_parsed == 2

    payload = json.loads((settings.output_dir / "edition.json").read_text())
    nova = payload["categories"]["fundraising"][0]
    assert len(nova["source_urls"]) >= 2  # multiple source links preserved
    assert "novaai" in nova["headline"].lower()


async def test_repeated_generation_creates_new_latest_edition(settings):
    articles = load_rss_articles(settings, "rss/techcrunch.xml", TC_FEED, "TechCrunch Startups")
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings,
        provider=MockLLMProvider(demo_llm_responses()),
        repository=repository,
    )

    first = await pipeline.run(articles_override=articles)
    second = await pipeline.run(articles_override=articles)

    assert first.edition_id != second.edition_id
    latest = repository.get_latest()
    assert latest is not None and latest.edition_id == second.edition_id
    assert repository.count() == 2
    assert repository.get_by_id(first.edition_id) is not None
