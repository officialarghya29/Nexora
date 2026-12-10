"""Async HTTP client with timeouts, retries and bounded concurrency."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import FetchError
from app.core.logging import get_logger

logger = get_logger(__name__)

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class HttpClient:
    """Small wrapper around httpx.AsyncClient with explicit retry semantics."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds),
            follow_redirects=True,
            headers={
                "User-Agent": settings.http_user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml,application/rss+xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        self.retry_count = 0

    async def _get_response(self, url: str) -> httpx.Response:
        last_error: Exception | None = None
        attempts = self.settings.http_retries + 1

        for attempt in range(1, attempts + 1):
            try:
                response = await self._client.get(url)
                if response.status_code in RETRYABLE_STATUS and attempt < attempts:
                    self.retry_count += 1
                    await asyncio.sleep(self.settings.http_backoff_base * (2 ** (attempt - 1)))
                    continue
                if response.status_code >= 400:
                    raise FetchError(
                        f"HTTP {response.status_code} while fetching source",
                        url=url,
                        status=response.status_code,
                        attempts=attempt,
                    )
                return response
            except FetchError:
                raise
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPError) as exc:
                last_error = exc
                logger.warning(
                    "http_request_failed",
                    extra={"url": url, "attempt": attempt, "error": str(exc)},
                )
                if attempt < attempts:
                    self.retry_count += 1
                    await asyncio.sleep(self.settings.http_backoff_base * (2 ** (attempt - 1)))

        raise FetchError(
            f"request failed after {attempts} attempt(s): {last_error}",
            url=url,
            attempts=attempts,
        )

    async def get_text(self, url: str) -> str:
        return (await self._get_response(url)).text

    async def get_bytes(self, url: str) -> bytes:
        return (await self._get_response(url)).content

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "HttpClient":
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        await self.aclose()
