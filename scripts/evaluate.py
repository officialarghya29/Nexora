"""Run the deterministic evaluation harness and write evaluation/report.md|json."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.harness import run_all  # noqa: E402


def main() -> None:
    summary = asyncio.run(run_all())
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
