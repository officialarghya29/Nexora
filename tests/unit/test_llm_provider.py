"""OpenAI-compatible provider tests using mocked HTTP."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from app.core.exceptions import ConfigurationError, LLMError
from app.intelligence.llm_provider import (
    LLMUsage,
    MockLLMProvider,
    OpenAICompatibleProvider,
    build_provider,
    estimate_cost,
)

BASE_URL = "https://api.test.local/v1"
CHAT_URL = f"{BASE_URL}/chat/completions"


def openai_settings(settings, **overrides):
    base = {
        "llm_provider": "openai",
        "llm_api_key": "test-key",
        "llm_base_url": BASE_URL,
        "llm_model": "test-model",
        "llm_max_retries": 0,
    }
    base.update(overrides)
    return settings.model_copy(update=base)


def completion_payload(content: str = '{"ok": true}', usage: bool = True) -> dict:
    payload = {
        "model": "test-model",
        "choices": [{"message": {"role": "assistant", "content": content}}],
    }
    if usage:
        payload["usage"] = {
            "prompt_tokens": 120,
            "completion_tokens": 30,
            "total_tokens": 150,
        }
    return payload


def test_openai_provider_requires_api_key(settings):
    with pytest.raises(ConfigurationError):
        OpenAICompatibleProvider(
            openai_settings(settings, llm_api_key=None)
        )


@respx.mock
async def test_openai_provider_parses_completion_and_usage(settings):
    route = respx.post(CHAT_URL).mock(
        return_value=httpx.Response(200, json=completion_payload())
    )
    provider = OpenAICompatibleProvider(openai_settings(settings))
    try:
        response = await provider.complete(
            system_prompt="system rules", user_prompt="extract this cluster"
        )
    finally:
        await provider.aclose()

    assert response.text == '{"ok": true}'
    assert response.provider == "openai"
    assert response.model == "test-model"
    assert response.usage.available is True
    assert response.usage.input_tokens == 120
    assert response.usage.output_tokens == 30
    assert response.usage.total_tokens == 150

    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1]["content"] == "extract this cluster"


@respx.mock
async def test_openai_provider_retries_server_errors(settings):
    route = respx.post(CHAT_URL).mock(
        side_effect=[
            httpx.Response(503, text="unavailable"),
            httpx.Response(200, json=completion_payload()),
        ]
    )
    provider = OpenAICompatibleProvider(
        openai_settings(settings, llm_max_retries=1)
    )
    try:
        response = await provider.complete(system_prompt="s", user_prompt="u")
    finally:
        await provider.aclose()

    assert route.call_count == 2
    assert response.usage.total_tokens == 150


@respx.mock
async def test_openai_provider_raises_on_client_error(settings):
    respx.post(CHAT_URL).mock(
        return_value=httpx.Response(400, json={"error": {"message": "bad request"}})
    )
    provider = OpenAICompatibleProvider(openai_settings(settings))
    try:
        with pytest.raises(LLMError):
            await provider.complete(system_prompt="s", user_prompt="u")
    finally:
        await provider.aclose()


@respx.mock
async def test_openai_provider_rejects_empty_choices(settings):
    respx.post(CHAT_URL).mock(
        return_value=httpx.Response(200, json={"model": "test-model", "choices": []})
    )
    provider = OpenAICompatibleProvider(openai_settings(settings))
    try:
        with pytest.raises(LLMError):
            await provider.complete(system_prompt="s", user_prompt="u")
    finally:
        await provider.aclose()


def test_cost_estimate_uses_configured_pricing(settings):
    priced = settings.model_copy(
        update={"llm_input_price_per_1k": 0.001, "llm_output_price_per_1k": 0.002}
    )
    usage = LLMUsage(
        input_tokens=1000, output_tokens=500, total_tokens=1500, available=True
    )
    assert estimate_cost(usage, priced) == pytest.approx(0.002)


def test_cost_estimate_is_none_without_pricing_or_usage(settings):
    usage = LLMUsage(
        input_tokens=1000, output_tokens=500, total_tokens=1500, available=True
    )
    assert estimate_cost(usage, settings) is None
    unavailable = LLMUsage(available=False)
    priced = settings.model_copy(
        update={"llm_input_price_per_1k": 0.001, "llm_output_price_per_1k": 0.002}
    )
    assert estimate_cost(unavailable, priced) is None


def test_default_provider_is_mock(settings):
    provider = build_provider(settings)
    assert isinstance(provider, MockLLMProvider)
