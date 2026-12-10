"""FastAPI endpoint integration tests."""

from __future__ import annotations

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.ingestion.base import SourceConfig
from app.intelligence.llm_provider import MockLLMProvider
from app.main import create_app
from tests.conftest import demo_llm_responses, fixture_text
from tests.integration.test_pipeline import mock_all_http, fixture_sources


def test_latest_returns_404_when_no_edition(settings):
    app = create_app(settings=settings)
    with TestClient(app) as client:
        response = client.get("/editions/latest")
        assert response.status_code == 404
        assert response.json()["detail"]["error"] == "NotFound"


@respx.mock
def test_generate_then_latest(settings):
    mock_all_http()
    app = create_app(
        settings=settings,
        provider=MockLLMProvider(demo_llm_responses()),
        sources=fixture_sources(),
    )
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["editions_stored"] == 0

        generated = client.post("/editions/generate")
        assert generated.status_code == 201
        assert generated.headers["x-request-id"]
        assert float(generated.headers["x-process-time-ms"]) >= 0
        body = generated.json()
        assert body["status"] == "completed"
        assert body["edition_id"]
        assert body["items_fetched"] == 9
        assert body["stories_published"] == 3
        assert body["stories_requiring_review"] == 0
        assert body["statistics"]["duplicates_merged"] == 3
        assert body["markdown_path"].endswith("edition.md")
        assert body["json_path"].endswith("edition.json")

        latest = client.get("/editions/latest")
        assert latest.status_code == 200
        payload = latest.json()
        assert payload["edition_id"] == body["edition_id"]
        assert payload["total_stories"] == 3
        assert set(payload["categories"]) == {
            "fundraising", "talent_leadership", "startups_hiring"
        }
        assert payload["markdown"].startswith("# Technology & Startup Intelligence")
        assert payload["generation_statistics"]["items_published"] == 3

        health_after = client.get("/health")
        assert health_after.json()["editions_stored"] == 1

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        text = metrics.text
        assert "nexora_editions_stored 1" in text
        assert "nexora_articles_published_total" in text
        assert "nexora_http_requests_total" in text
        assert "nexora_llm_requests_total" in text


@respx.mock
def test_generation_failure_returns_structured_500(settings):
    settings = settings.model_copy(update={"llm_max_retries": 1})
    feed_url = "https://feeds.example.com/techcrunch.xml"
    respx.get(feed_url).mock(
        return_value=httpx.Response(200, text=fixture_text("rss/techcrunch.xml"))
    )
    sources = [SourceConfig(name="TechCrunch Startups", type="rss", url=feed_url)]
    app = create_app(
        settings=settings,
        provider=MockLLMProvider([RuntimeError("provider down")]),
        sources=sources,
    )
    with TestClient(app) as client:
        response = client.post("/editions/generate")
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert detail["error"] == "PipelineError"
        assert "LLM" in detail["message"]
        assert client.get("/editions/latest").status_code == 404


def test_swagger_documentation_is_available(settings):
    app = create_app(settings=settings)
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200
        schema = client.get("/openapi.json").json()
        assert "/editions/generate" in schema["paths"]
        assert "/editions/latest" in schema["paths"]
