"""Process-local metrics for operational visibility.

Metrics reset when the process restarts. They are exposed in Prometheus text format
and intentionally contain no user data.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class MetricsRegistry:
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    pipeline_runs: int = 0
    pipeline_empty_runs: int = 0
    pipeline_failures: int = 0
    articles_fetched: int = 0
    articles_published: int = 0
    llm_requests: int = 0
    llm_failures: int = 0
    last_duration_seconds: float = 0.0
    http_requests: int = 0
    http_errors: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def record_pipeline(self, summary: Any) -> None:
        with self._lock:
            self.pipeline_runs += 1
            if summary.status == "completed_empty" or summary.stories_published == 0:
                self.pipeline_empty_runs += 1
            self.articles_fetched += summary.items_fetched
            self.articles_published += summary.stories_published
            self.llm_requests += summary.statistics.llm_requests
            self.llm_failures += summary.statistics.llm_failures
            self.last_duration_seconds = summary.duration_seconds

    def record_pipeline_failure(self) -> None:
        with self._lock:
            self.pipeline_failures += 1

    def record_http(self, status_code: int) -> None:
        with self._lock:
            self.http_requests += 1
            if status_code >= 400:
                self.http_errors += 1

    def render(self, editions_stored: int, app_version: str = "1.0.0") -> str:
        uptime = (datetime.now(timezone.utc) - self.started_at).total_seconds()
        lines = [
            "# HELP nexora_pipeline_runs_total Completed pipeline runs.",
            "# TYPE nexora_pipeline_runs_total counter",
            f"nexora_pipeline_runs_total {self.pipeline_runs}",
            "# HELP nexora_pipeline_empty_runs_total Runs that published no eligible stories.",
            "# TYPE nexora_pipeline_empty_runs_total counter",
            f"nexora_pipeline_empty_runs_total {self.pipeline_empty_runs}",
            "# HELP nexora_pipeline_failures_total Failed pipeline runs.",
            "# TYPE nexora_pipeline_failures_total counter",
            f"nexora_pipeline_failures_total {self.pipeline_failures}",
            "# HELP nexora_articles_fetched_total Articles fetched across runs.",
            "# TYPE nexora_articles_fetched_total counter",
            f"nexora_articles_fetched_total {self.articles_fetched}",
            "# HELP nexora_articles_published_total Stories published across runs.",
            "# TYPE nexora_articles_published_total counter",
            f"nexora_articles_published_total {self.articles_published}",
            "# HELP nexora_llm_requests_total LLM extraction attempts.",
            "# TYPE nexora_llm_requests_total counter",
            f"nexora_llm_requests_total {self.llm_requests}",
            "# HELP nexora_llm_failures_total Failed LLM extraction attempts.",
            "# TYPE nexora_llm_failures_total counter",
            f"nexora_llm_failures_total {self.llm_failures}",
            "# HELP nexora_last_run_duration_seconds Duration of the last pipeline run.",
            "# TYPE nexora_last_run_duration_seconds gauge",
            f"nexora_last_run_duration_seconds {self.last_duration_seconds:.4f}",
            "# HELP nexora_http_requests_total HTTP requests served.",
            "# TYPE nexora_http_requests_total counter",
            f"nexora_http_requests_total {self.http_requests}",
            "# HELP nexora_http_errors_total HTTP responses with status >= 400.",
            "# TYPE nexora_http_errors_total counter",
            f"nexora_http_errors_total {self.http_errors}",
            "# HELP nexora_editions_stored Number of persisted editions.",
            "# TYPE nexora_editions_stored gauge",
            f"nexora_editions_stored {editions_stored}",
            "# HELP nexora_uptime_seconds Process uptime.",
            "# TYPE nexora_uptime_seconds gauge",
            f"nexora_uptime_seconds {uptime:.1f}",
            "# HELP nexora_app_info Build information.",
            "# TYPE nexora_app_info gauge",
            f'nexora_app_info{{version="{app_version}"}} 1',
            "",
        ]
        return "\n".join(lines)


METRICS = MetricsRegistry()
