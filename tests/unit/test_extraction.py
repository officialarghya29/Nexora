"""LLM extraction: validation, retries, mocked provider behavior."""

from __future__ import annotations

import json

from app.intelligence.extractor import (
    ExtractionEngine,
    normalize_payload,
    parse_json_response,
)
from app.intelligence.llm_provider import MockLLMProvider
from app.intelligence.prompts import SYSTEM_PROMPT, build_extraction_prompt
from app.models.extraction import (
    FundraisingStory,
    RelevanceVerdict,
    StartupsHiringStory,
)
from tests.conftest import NOVA_TC_URL, make_article, make_cluster


def _valid_response(url: str = NOVA_TC_URL) -> dict:
    return {
        "relevance": "relevant",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $12M Series A",
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": ["Vertex Ventures"],
            "summary": "NovaAI raised $12M in Series A funding after expanding its platform.",
            "source_urls": [url],
            "confidence": 0.9,
        },
        "reason": None,
    }


def _cluster():
    return make_cluster(make_article(url=NOVA_TC_URL))


def test_placeholder_optional_values_are_normalized_to_none():
    hiring = StartupsHiringStory(
        category="startups_hiring",
        headline="Lattice Labs is hiring engineers",
        company="Lattice Labs",
        summary="Lattice Labs is hiring engineers.",
        stage="N/A",
        notable_roles=["platform engineer", "Not disclosed", "platform engineer"],
        apply_or_source_url="Unknown",
    )
    assert hiring.stage is None
    assert hiring.notable_roles == ["platform engineer"]
    assert hiring.apply_or_source_url is None

    funding = FundraisingStory(
        category="fundraising",
        headline="NovaAI raises $12M",
        company="NovaAI",
        summary="NovaAI raised $12M.",
        investors=["Vertex Ventures", "Undisclosed", "n/a"],
    )
    assert funding.investors == ["Vertex Ventures"]


async def test_valid_structured_response_is_accepted(settings):
    engine = ExtractionEngine(MockLLMProvider(_valid_response()), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.error is None
    assert outcome.relevance is RelevanceVerdict.RELEVANT
    assert isinstance(outcome.story, FundraisingStory)
    assert outcome.story.company == "NovaAI"
    assert engine.requests == 1 and engine.failures == 0


async def test_invalid_json_is_retried_then_succeeds(settings):
    settings = settings.model_copy(update={"llm_max_retries": 1})
    provider = MockLLMProvider(["this is not json", json.dumps(_valid_response())])
    engine = ExtractionEngine(provider, settings)
    outcome = await engine.extract(_cluster())

    assert outcome.story is not None
    assert outcome.attempts == 2
    assert engine.requests == 2
    assert engine.failures == 1
    assert engine.retries == 1


async def test_all_invalid_responses_return_error_not_crash(settings):
    settings = settings.model_copy(update={"llm_max_retries": 1})
    engine = ExtractionEngine(MockLLMProvider(["bad", "{broken"]), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.story is None
    assert outcome.error
    assert engine.failures == 2


async def test_provider_exception_is_handled(settings):
    settings = settings.model_copy(update={"llm_max_retries": 0})
    engine = ExtractionEngine(MockLLMProvider([RuntimeError("provider down")]), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.story is None
    assert "provider down" in (outcome.error or "")


async def test_missing_required_field_is_rejected(settings):
    settings = settings.model_copy(update={"llm_max_retries": 0})
    broken = _valid_response()
    del broken["story"]["company"]
    engine = ExtractionEngine(MockLLMProvider([broken]), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.story is None
    assert outcome.error


async def test_invented_source_url_is_replaced_and_flagged(settings):
    response = _valid_response()
    response["story"]["source_urls"] = ["https://fabricated.example.com/made-up"]
    engine = ExtractionEngine(MockLLMProvider([response]), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.story is not None
    assert outcome.story.source_urls == [NOVA_TC_URL]
    assert outcome.story.needs_review is True
    assert "not supplied" in (outcome.story.review_reason or "")


async def test_omitted_source_urls_are_stamped_from_collected_articles(settings):
    response = _valid_response()
    del response["story"]["source_urls"]
    engine = ExtractionEngine(MockLLMProvider([response]), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.error is None
    assert outcome.story is not None
    assert outcome.story.source_urls == [NOVA_TC_URL]
    assert "not supplied" not in (outcome.story.review_reason or "")
    assert engine.requests == 1


async def test_category_wrapper_shape_is_normalized(settings):
    wrapped = {
        "fundraising": {
            "headline": "NovaAI raises $12M Series A",
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": [],
            "summary": "NovaAI raised $12M in Series A funding.",
        }
    }
    engine = ExtractionEngine(MockLLMProvider([wrapped]), settings)
    outcome = await engine.extract(_cluster())

    assert outcome.error is None
    assert isinstance(outcome.story, FundraisingStory)
    assert outcome.story.source_urls == [NOVA_TC_URL]


def test_normalize_payload_recovers_nested_story_wrapper():
    payload = {
        "relevance": "relevant",
        "story": {
            "talent_leadership": {
                "headline": "Ada joins Helio",
                "person": "Ada",
                "summary": "Ada joined Helio.",
            }
        },
    }
    normalized = normalize_payload(payload)
    assert normalized["story"]["category"] == "talent_leadership"
    assert normalized["story"]["person"] == "Ada"


async def test_irrelevant_verdict_is_preserved(settings):
    engine = ExtractionEngine(
        MockLLMProvider([{"relevance": "irrelevant", "story": None, "reason": "coffee"}]),
        settings,
    )
    outcome = await engine.extract(_cluster())

    assert outcome.story is None
    assert outcome.relevance is RelevanceVerdict.IRRELEVANT


async def test_mock_usage_is_reported_as_unavailable(settings):
    engine = ExtractionEngine(MockLLMProvider(_valid_response()), settings)
    await engine.extract(_cluster())
    stats = engine.statistics()

    assert stats["llm_usage_available"] is False
    assert stats["llm_tokens_total"] is None
    assert stats["llm_cost_estimate"] is None


def test_parse_json_response_tolerates_fences_and_prose():
    text = 'Here you go:\n```json\n{"relevance": "irrelevant", "story": null}\n```'
    parsed = parse_json_response(text)
    assert parsed["relevance"] == "irrelevant"

    with_fences = '```json\n{"a": 1}\n```'
    assert parse_json_response(with_fences) == {"a": 1}


def test_prompt_contains_source_grounding_rules_and_supplied_urls():
    cluster = make_cluster(make_article(url=NOVA_TC_URL))
    prompt = build_extraction_prompt(cluster)
    assert "Use ONLY information explicitly present" in SYSTEM_PROMPT
    assert "Never invent" in SYSTEM_PROMPT
    assert NOVA_TC_URL in prompt
    assert "Allowed source URLs" in prompt
    assert cluster.primary_title in prompt
