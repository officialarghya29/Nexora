"""Provider-independent LLM abstraction with a deterministic mock provider."""

from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from typing import Any, Callable, Sequence

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, LLMError
from app.core.logging import get_logger

logger = get_logger(__name__)

MockResponse = str | dict[str, Any] | Exception


class LLMUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    available: bool = False


class LLMResponse(BaseModel):
    text: str
    usage: LLMUsage = Field(default_factory=LLMUsage)
    model: str = "unknown"
    provider: str = "unknown"


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def complete(self, *, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Return a completion for the supplied prompts."""

    async def aclose(self) -> None:  # pragma: no cover - optional cleanup
        return None


class MockLLMProvider(LLMProvider):
    """Deterministic provider used by tests, offline demos and CI.

    ``responses`` may be:
    - a dict mapping a substring of the prompt (e.g. a source URL) to a response
      (with an optional ``default`` key),
    - a list of responses consumed in order,
    - a callable receiving (system_prompt, user_prompt),
    - or None, which always returns an "irrelevant" verdict.
    A response may be a dict (serialized to JSON), a raw string, or an Exception
    instance to simulate provider failure.
    """

    name = "mock"

    def __init__(self, responses: Any = None) -> None:
        self.responses = responses
        self.call_count = 0

    def _select(self, system_prompt: str, user_prompt: str) -> MockResponse:
        combined = f"{system_prompt}\n{user_prompt}"
        if callable(self.responses):
            return self.responses(system_prompt, user_prompt)
        if isinstance(self.responses, dict) and not {
            "relevance", "story"
        }.intersection(self.responses):
            # A dict without response-shape keys is a mapping of prompt
            # substrings to responses.
            for key, value in self.responses.items():
                if key and key != "default" and key in combined:
                    return value
            return self.responses.get(
                "default",
                {"relevance": "irrelevant", "story": None, "reason": "mock: no matching response"},
            )
        if isinstance(self.responses, (dict, str)):
            return self.responses
        if isinstance(self.responses, Sequence) and not isinstance(self.responses, str):
            if not self.responses:
                return {"relevance": "irrelevant", "story": None, "reason": "mock: empty"}
            return self.responses[min(self.call_count - 1, len(self.responses) - 1)]
        return {"relevance": "irrelevant", "story": None, "reason": "mock: no response configured"}

    async def complete(self, *, system_prompt: str, user_prompt: str) -> LLMResponse:
        self.call_count += 1
        selected = self._select(system_prompt, user_prompt)
        if isinstance(selected, Exception):
            raise selected
        text = selected if isinstance(selected, str) else json.dumps(selected)
        return LLMResponse(
            text=text,
            usage=LLMUsage(available=False),
            model="mock-llm",
            provider="mock",
        )


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI-compatible chat completions adapter (OpenAI, OpenRouter, ...)."""

    name = "openai"

    def __init__(self, settings: Settings) -> None:
        if not settings.llm_api_key:
            raise ConfigurationError("LLM_API_KEY is required when LLM_PROVIDER=openai")
        self.settings = settings
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.llm_timeout_seconds),
            headers={
                "Authorization": f"Bearer {settings.llm_api_key}",
                "Content-Type": "application/json",
            },
        )

    async def complete(self, *, system_prompt: str, user_prompt: str) -> LLMResponse:
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.settings.llm_temperature,
            "response_format": {"type": "json_object"},
        }
        attempts = self.settings.llm_max_retries + 1
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                response = await self._client.post(url, json=payload)
                if response.status_code in {429, 500, 502, 503, 504} and attempt < attempts:
                    await asyncio.sleep(min(2 ** (attempt - 1), 8))
                    continue
                if response.status_code >= 400:
                    raise LLMError(
                        f"LLM API error {response.status_code}: {response.text[:300]}",
                        status=response.status_code,
                    )
                data = response.json()
                choices = data.get("choices") or []
                if not choices:
                    raise LLMError("LLM response contained no choices")
                content = choices[0].get("message", {}).get("content") or ""
                usage_raw = data.get("usage") or {}
                usage = LLMUsage(
                    input_tokens=usage_raw.get("prompt_tokens"),
                    output_tokens=usage_raw.get("completion_tokens"),
                    total_tokens=usage_raw.get("total_tokens"),
                    available=bool(usage_raw),
                )
                return LLMResponse(
                    text=content,
                    usage=usage,
                    model=data.get("model", self.settings.llm_model),
                    provider="openai",
                )
            except LLMError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "llm_request_failed",
                    extra={"attempt": attempt, "error": str(exc)},
                )
                if attempt < attempts:
                    await asyncio.sleep(min(2 ** (attempt - 1), 8))
        raise LLMError(f"LLM request failed after {attempts} attempt(s): {last_error}")

    async def aclose(self) -> None:
        await self._client.aclose()


def build_provider(settings: Settings, mock_responses: Any = None) -> LLMProvider:
    if settings.llm_provider == "openai":
        return OpenAICompatibleProvider(settings)
    return MockLLMProvider(mock_responses)


def estimate_cost(usage: LLMUsage, settings: Settings) -> float | None:
    """Return an honest cost estimate only when usage and pricing are available."""
    if (
        not usage.available
        or usage.input_tokens is None
        or usage.output_tokens is None
        or settings.llm_input_price_per_1k is None
        or settings.llm_output_price_per_1k is None
    ):
        return None
    cost = (
        usage.input_tokens / 1000 * settings.llm_input_price_per_1k
        + usage.output_tokens / 1000 * settings.llm_output_price_per_1k
    )
    return round(cost, 6)
