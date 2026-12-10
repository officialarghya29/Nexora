"""Command-line interface for running and inspecting the pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from app.core.config import Settings
from app.core.logging import setup_logging
from app.database.repository import EditionRepository
from app.digest.json_builder import build_edition_json
from app.pipeline.orchestrator import NewsPipeline


async def _generate(args: argparse.Namespace) -> int:
    overrides: dict = {}
    if args.provider:
        overrides["llm_provider"] = args.provider
    settings = Settings(**overrides)
    setup_logging(settings.log_level)
    pipeline = NewsPipeline(settings)
    try:
        summary = await pipeline.run()
    finally:
        await pipeline.aclose()
    print(json.dumps(summary.to_dict(), indent=2, default=str))
    return 0


def _latest(args: argparse.Namespace) -> int:
    settings = Settings()
    repository = EditionRepository(settings.database_url)
    repository.init_db()
    edition = repository.get_latest()
    if edition is None:
        print("No editions have been published yet.", file=sys.stderr)
        return 1
    print(json.dumps(build_edition_json(edition), indent=2, default=str))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="nexora", description="Nexora news intelligence pipeline")
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="run the complete pipeline")
    generate.add_argument(
        "--provider",
        choices=["mock", "openai"],
        default=None,
        help="override LLM_PROVIDER for this run",
    )
    generate.set_defaults(func=lambda args: asyncio.run(_generate(args)))

    latest = subparsers.add_parser("latest", help="print the latest published edition as JSON")
    latest.set_defaults(func=_latest)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
