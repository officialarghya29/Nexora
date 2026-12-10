"""Edge cases: empty runs, LLM failures, caps, DB failures, partial data."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.core.exceptions import PersistenceError, PipelineError
from app.database.repository import EditionRepository
from app.ingestion.base import SourceConfig
from app.ingestion.http import HttpClient
from app.ingestion.rss_connector import RSSConnector
from app.intelligence.llm_provider import MockLLMProvider
from app.pipeline.orchestrator import NewsPipeline
from tests.conftest import (
    demo_llm_responses,
    fixture_text,
    make_article,
)

FEED_URL = "https://feeds.example.com/techcrunch.xml"


def _articles(settings):
    config = SourceConfig(name="TechCrunch Startups", type="rss", url=FEED_URL, max_items=10)
    connector = RSSConnector(config, None, settings)  # type: ignore[arg-type]
    parsed = connector.parse(fixture_text("rss/techcrunch.xml"))
    valid, _ = connector.validate(connector.normalize(parsed))
    return valid


async def test_empty_input_produces_graceful_empty_edition(settings):
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    summary = await pipeline.run(articles_override=[])

    assert summary.status == "completed_empty"
    assert summary.stories_published == 0
    assert summary.statistics.items_published == 0
    markdown = (settings.output_dir / "edition.md").read_text()
    assert "No eligible stories" in markdown
    assert "No stories were fabricated" in markdown
    latest = repository.get_latest()
    assert latest is not None and latest.total_stories == 0


async def test_too_short_articles_are_rejected(settings):
    tiny = make_article(title="Tiny note", url="https://example.com/tiny", text="Just a short note.")
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    summary = await pipeline.run(articles_override=[tiny])

    assert summary.statistics.items_rejected >= 1
    assert summary.total_clusters == 0
    assert summary.status == "completed_empty"


async def test_all_llm_failures_block_publication(settings):
    settings = settings.model_copy(update={"llm_max_retries": 1})
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings,
        provider=MockLLMProvider([RuntimeError("provider down")]),
        repository=repository,
    )

    with pytest.raises(PipelineError):
        await pipeline.run(articles_override=[make_article()])
    assert repository.count() == 0


async def test_failed_run_preserves_previous_edition(settings):
    repository = EditionRepository(settings.database_url)
    good = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    first = await good.run(articles_override=_articles(settings))
    assert repository.get_latest() is not None

    settings_failing = settings.model_copy(update={"llm_max_retries": 0})
    failing = NewsPipeline(
        settings_failing,
        provider=MockLLMProvider([RuntimeError("boom")]),
        repository=repository,
    )
    with pytest.raises(PipelineError):
        await failing.run(articles_override=[make_article()])

    latest = repository.get_latest()
    assert latest is not None and latest.edition_id == first.edition_id
    assert repository.count() == 1


async def test_malformed_llm_json_is_retried_successfully(settings):
    settings = settings.model_copy(update={"llm_max_retries": 1})
    repository = EditionRepository(settings.database_url)
    provider = MockLLMProvider(["not valid json", demo_llm_responses()["NovaAI"]])
    pipeline = NewsPipeline(settings, provider=provider, repository=repository)

    summary = await pipeline.run(articles_override=[make_article()])

    assert summary.status == "completed"
    assert summary.stories_published == 1
    assert summary.statistics.llm_requests == 2
    assert summary.statistics.llm_failures == 1
    assert summary.statistics.retries == 1


async def test_max_digest_stories_caps_publication(settings):
    settings = settings.model_copy(update={"max_digest_stories": 1})
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    summary = await pipeline.run(articles_override=_articles(settings))

    assert summary.stories_extracted == 3
    assert summary.stories_published == 1
    assert summary.statistics.stories_filtered == 2


async def test_irrelevant_story_is_not_forced_into_a_category(settings):
    coffee = make_article(
        title="Our favourite coffee brewing gadgets of the year",
        url="https://techcrunch.com/2026/12/07/coffee-brewing-gadgets/",
        text=(
            "We tested espresso machines, pour-over kettles and grinders in search of the best "
            "cup of coffee. This guide covers flavour, price and ease of cleaning for home baristas."
        ),
    )
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    summary = await pipeline.run(articles_override=[coffee])

    assert summary.statistics.stories_extracted == 0
    assert summary.status == "completed_empty"


async def test_database_failure_is_reported_as_pipeline_failure(settings, monkeypatch):
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )

    def fail_save(*args, **kwargs):
        raise PersistenceError("disk is read-only")

    monkeypatch.setattr(repository, "save_edition", fail_save)
    with pytest.raises(PipelineError):
        await pipeline.run(articles_override=[make_article()])


@respx.mock
async def test_source_warnings_are_persisted_in_edition_statistics(settings):
    good = SourceConfig(name="Good Feed", type="rss", url=FEED_URL)
    bad = SourceConfig(
        name="Bad Feed", type="rss", url="https://feeds.example.com/bad.xml"
    )
    respx.get(good.url).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/techcrunch.xml"))
    )
    respx.get(bad.url).mock(return_value=httpx.Response(503, text="unavailable"))

    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings,
        provider=MockLLMProvider(demo_llm_responses()),
        repository=repository,
        sources=[good, bad],
    )
    summary = await pipeline.run()

    latest = repository.get_latest()
    assert latest is not None
    assert summary.warnings
    assert latest.generation_statistics.errors == summary.warnings
    assert any("Bad Feed" in warning for warning in summary.warnings)


async def test_failed_persistence_keeps_previous_latest_output(settings, monkeypatch):
    repository = EditionRepository(settings.database_url)
    good = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    first = await good.run(articles_override=[make_article()])
    first_markdown = (settings.output_dir / "edition.md").read_text()

    failing = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )

    def fail_save(*args, **kwargs):
        raise PersistenceError("disk is read-only")

    monkeypatch.setattr(repository, "save_edition", fail_save)
    with pytest.raises(PipelineError):
        await failing.run(articles_override=[make_article()])

    latest = repository.get_latest()
    assert latest is not None and latest.edition_id == first.edition_id
    assert (settings.output_dir / "edition.md").read_text() == first_markdown


async def test_relevance_filter_drops_low_signal_story(settings, monkeypatch):
    monkeypatch.setattr("app.pipeline.orchestrator.relevance_score", lambda *args, **kwargs: 0.05)
    repository = EditionRepository(settings.database_url)
    pipeline = NewsPipeline(
        settings, provider=MockLLMProvider(demo_llm_responses()), repository=repository
    )
    summary = await pipeline.run(articles_override=[make_article()])

    assert summary.stories_extracted == 1
    assert summary.stories_published == 0
    assert summary.statistics.stories_filtered == 1


async def test_http_timeout_is_isolated_to_source(settings):
    config = SourceConfig(name="Slow Feed", type="rss", url=FEED_URL)
    http = HttpClient(settings)
    with respx.mock:
        respx.get(FEED_URL).mock(side_effect=httpx.ReadTimeout("timed out"))
        try:
            result = await RSSConnector(config, http, settings).fetch()
        finally:
            await http.aclose()

    assert result.articles == []
    assert result.errors
