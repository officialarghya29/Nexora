"""Validated structured extraction with retries and source-URL enforcement."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import LLMError, LLMResponseError
from app.core.logging import get_logger
from app.intelligence.llm_provider import LLMProvider, LLMUsage, estimate_cost
from app.intelligence.prompts import (
    SYSTEM_PROMPT,
    build_correction_prompt,
    build_extraction_prompt,
)
from app.models.extraction import Category, ExtractionResponse, RelevanceVerdict
from app.models.story import StoryCluster

logger = get_logger(__name__)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_response(text: str) -> dict:
    """Parse JSON from an LLM response, tolerating fences and surrounding prose."""
    if not text or not text.strip():
        raise LLMResponseError("empty LLM response")
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            raise LLMResponseError("LLM JSON response must be an object")
        return payload
    raise LLMResponseError("LLM response is not valid JSON")


def normalize_payload(payload: dict) -> dict:
    """Recover the two wrapper shapes models occasionally return.

    Some models nest the category object directly under its category name, or
    return ``{"story": {"fundraising": {...}}}`` without the discriminator.
    Both are unambiguous to repair, so they do not cost a retry.
    """
    categories = {category.value for category in Category}

    def unwrap(value: object) -> dict | None:
        if not isinstance(value, dict) or "category" in value:
            return None
        keys = [key for key in value if key in categories]
        if len(keys) == 1 and isinstance(value[keys[0]], dict):
            key = keys[0]
            return {"category": key, **value[key]}
        return None

    story = unwrap(payload.get("story"))
    if story is not None:
        return {**payload, "story": story}

    if "story" not in payload and "relevance" not in payload:
        keys = [key for key in payload if key in categories]
        if len(keys) == 1 and isinstance(payload[keys[0]], dict):
            key = keys[0]
            return {
                **payload,
                "relevance": "relevant",
                "story": {"category": key, **payload[key]},
            }
    return payload


@dataclass
class ExtractionOutcome:
    cluster: StoryCluster
    story: object | None = None
    relevance: RelevanceVerdict | None = None
    attempts: int = 0
    error: str | None = None
    raw_text: str | None = None
    usage: LLMUsage = field(default_factory=LLMUsage)


class ExtractionEngine:
    """Calls the provider and validates output against strict contracts."""

    def __init__(self, provider: LLMProvider, settings: Settings) -> None:
        self.provider = provider
        self.settings = settings
        self.requests = 0
        self.failures = 0
        self.retries = 0
        self.tokens_input = 0
        self.tokens_output = 0
        self.usage_available = False
        self.cost_estimate: float | None = None
        self._total_cost = 0.0
        self._cost_configured = (
            settings.llm_input_price_per_1k is not None
            and settings.llm_output_price_per_1k is not None
        )

    def _record_usage(self, usage: LLMUsage) -> None:
        if not usage.available:
            return
        self.usage_available = True
        self.tokens_input += usage.input_tokens or 0
        self.tokens_output += usage.output_tokens or 0
        cost = estimate_cost(usage, self.settings)
        if cost is not None:
            self._total_cost += cost
            self.cost_estimate = round(self._total_cost, 6)

    async def extract(self, cluster: StoryCluster) -> ExtractionOutcome:
        base_prompt = build_extraction_prompt(cluster, self.settings.llm_max_input_chars)
        allowed_urls = set(cluster.source_urls)
        attempts_allowed = self.settings.llm_max_retries + 1
        last_error = "unknown extraction failure"

        for attempt in range(1, attempts_allowed + 1):
            if attempt > 1:
                self.retries += 1
            prompt = base_prompt
            if attempt > 1:
                prompt += build_correction_prompt(last_error)
            self.requests += 1
            try:
                response = await self.provider.complete(
                    system_prompt=SYSTEM_PROMPT, user_prompt=prompt
                )
                self._record_usage(response.usage)
                payload = normalize_payload(parse_json_response(response.text))
                parsed = ExtractionResponse.model_validate(payload)
            except Exception as exc:  # noqa: BLE001 - one failure must not crash the pipeline
                self.failures += 1
                last_error = str(exc).replace("\n", " ")[:300]
                logger.warning(
                    "llm_extraction_failed",
                    extra={
                        "cluster_id": cluster.cluster_id,
                        "attempt": attempt,
                        "error": last_error,
                    },
                )
                continue

            if parsed.relevance is RelevanceVerdict.IRRELEVANT or parsed.story is None:
                return ExtractionOutcome(
                    cluster=cluster,
                    relevance=RelevanceVerdict.IRRELEVANT,
                    attempts=attempt,
                )

            story = parsed.story
            unapproved = [url for url in story.source_urls if url not in allowed_urls]
            # Provenance always comes from collected articles, never from the
            # model. This keeps citations grounded even when a model invents or
            # omits them.
            if unapproved:
                story = story.model_copy(
                    update={
                        "source_urls": list(cluster.source_urls),
                        "needs_review": True,
                        "review_reason": "LLM cited source URLs that were not supplied; replaced with collected source URLs.",
                    }
                )
            elif story.source_urls != list(cluster.source_urls):
                story = story.model_copy(
                    update={"source_urls": list(cluster.source_urls)}
                )

            return ExtractionOutcome(
                cluster=cluster,
                story=story,
                relevance=RelevanceVerdict.RELEVANT,
                attempts=attempt,
                raw_text=response.text,
                usage=response.usage,
            )

        return ExtractionOutcome(
            cluster=cluster,
            attempts=attempts_allowed,
            error=last_error,
        )

    def statistics(self) -> dict[str, object]:
        tokens_total = (
            self.tokens_input + self.tokens_output if self.usage_available else None
        )
        return {
            "llm_requests": self.requests,
            "llm_failures": self.failures,
            "retries": self.retries,
            "llm_tokens_input": self.tokens_input if self.usage_available else None,
            "llm_tokens_output": self.tokens_output if self.usage_available else None,
            "llm_tokens_total": tokens_total,
            "llm_cost_estimate": self.cost_estimate if self._cost_configured else None,
            "llm_usage_available": self.usage_available,
        }
