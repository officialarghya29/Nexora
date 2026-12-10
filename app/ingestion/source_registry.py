"""Loads source configuration separately from connector implementations."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.exceptions import SourceConfigError
from app.ingestion.base import SourceConfig


def load_sources(path: Path | str) -> list[SourceConfig]:
    source_path = Path(path)
    if not source_path.exists():
        raise SourceConfigError(f"source configuration not found: {source_path}")
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SourceConfigError(f"invalid source configuration JSON: {exc}") from exc

    raw_sources = payload.get("sources") if isinstance(payload, dict) else payload
    if not isinstance(raw_sources, list) or not raw_sources:
        raise SourceConfigError("source configuration must contain a non-empty 'sources' list")

    sources: list[SourceConfig] = []
    for index, item in enumerate(raw_sources):
        try:
            sources.append(SourceConfig.model_validate(item))
        except Exception as exc:  # noqa: BLE001
            raise SourceConfigError(f"invalid source at index {index}: {exc}") from exc

    names = [source.name for source in sources]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise SourceConfigError(
            "source names must be unique; duplicated: " + ", ".join(duplicates)
        )

    enabled = [source for source in sources if source.enabled]
    if not enabled:
        raise SourceConfigError("no enabled sources configured")
    return enabled
