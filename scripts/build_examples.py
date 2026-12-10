"""Generate examples/edition.md and examples/edition.json.

The sample is produced honestly and reproducibly: the articles come from the
bundled RSS fixtures (clearly fictional demo companies), HTTP is not involved,
and extraction uses MockLLMProvider with deterministic responses. No live news
or real LLM output is fabricated.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import BASE_DIR, Settings  # noqa: E402
from app.database.repository import EditionRepository  # noqa: E402
from app.ingestion.base import SourceConfig  # noqa: E402
from app.ingestion.rss_connector import RSSConnector  # noqa: E402
from app.intelligence.llm_provider import MockLLMProvider  # noqa: E402
from app.pipeline.orchestrator import NewsPipeline  # noqa: E402

FIXTURES = BASE_DIR / "tests" / "fixtures"
EXAMPLES = BASE_DIR / "examples"

NOVA_URL = "https://techcrunch.com/2026/12/08/novaai-raises-12m-series-a/?utm_source=rss&utm_medium=feed"
HELIO_URL = "https://techcrunch.com/2026/12/09/helio-robotics-appoints-mira-chen-cto/"
LATTICE_URL = "https://techcrunch.com/2026/12/09/lattice-labs-hiring-25-engineers/"

DEMO_RESPONSES = {
    "NovaAI": {
        "relevance": "relevant",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $12M Series A to expand its enterprise AI platform",
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": ["Vertex Ventures", "BrightPath Capital"],
            "summary": (
                "NovaAI raised $12 million in Series A funding led by Vertex Ventures, with "
                "participation from BrightPath Capital, to expand its engineering team and open "
                "an Austin office."
            ),
            "source_urls": [NOVA_URL],
            "confidence": 0.92,
        },
        "reason": None,
    },
    "Helio Robotics": {
        "relevance": "relevant",
        "story": {
            "category": "talent_leadership",
            "headline": "Helio Robotics appoints Mira Chen as chief technology officer",
            "person": "Mira Chen",
            "previous_role": "vice president of engineering at Northstar Systems",
            "new_role": "chief technology officer",
            "summary": (
                "Mira Chen joined Helio Robotics as chief technology officer after leading the "
                "robotics platform team at Northstar Systems."
            ),
            "source_urls": [HELIO_URL],
            "confidence": 0.9,
        },
        "reason": None,
    },
    "Lattice Labs": {
        "relevance": "relevant",
        "story": {
            "category": "startups_hiring",
            "headline": "Lattice Labs is hiring 25 engineers for its developer platform",
            "company": "Lattice Labs",
            "stage": "Series B",
            "notable_roles": [
                "platform engineer",
                "infrastructure engineer",
                "machine learning engineer",
            ],
            "apply_or_source_url": LATTICE_URL,
            "summary": (
                "Lattice Labs is hiring 25 engineers across platform, infrastructure and machine "
                "learning roles to support its European expansion."
            ),
            "source_urls": [LATTICE_URL],
            "confidence": 0.88,
        },
        "reason": None,
    },
    "default": {"relevance": "irrelevant", "story": None, "reason": "not startup news"},
}


def load_feed(settings: Settings, name: str, fixture: str) -> list:
    config = SourceConfig(
        name=name, type="rss", url=f"https://fixtures.local/{fixture}", max_items=10
    )
    connector = RSSConnector(config, None, settings)  # type: ignore[arg-type]
    parsed = connector.parse((FIXTURES / "rss" / fixture).read_text(encoding="utf-8"))
    valid, _ = connector.validate(connector.normalize(parsed))
    return valid


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'examples.db'}",
            output_dir=tmp_path / "output",
            min_article_chars=120,
            http_retries=0,
        )
        articles = load_feed(settings, "TechCrunch Startups", "techcrunch.xml")
        articles += load_feed(settings, "VentureBeat", "venturebeat.xml")

        pipeline = NewsPipeline(
            settings,
            provider=MockLLMProvider(DEMO_RESPONSES),
            repository=EditionRepository(settings.database_url),
        )
        summary = await pipeline.run(articles_override=articles)

        EXAMPLES.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(summary.markdown_path, EXAMPLES / "edition.md")
        shutil.copyfile(summary.json_path, EXAMPLES / "edition.json")

        note = (
            "\n---\n\n*Sample output generated offline with MockLLMProvider from the bundled "
            "RSS fixtures (fictional demo companies). It demonstrates the digest format; it is "
            "not live news.*\n"
        )
        with (EXAMPLES / "edition.md").open("a", encoding="utf-8") as handle:
            handle.write(note)

        payload = json.loads((EXAMPLES / "edition.json").read_text(encoding="utf-8"))
        print(
            json.dumps(
                {
                    "status": summary.status,
                    "edition_id": summary.edition_id,
                    "articles": summary.items_parsed,
                    "clusters": summary.total_clusters,
                    "duplicates_merged": summary.duplicates_merged,
                    "published": summary.stories_published,
                    "review": summary.stories_requiring_review,
                    "categories": list(payload["categories"]),
                    "markdown": str(EXAMPLES / "edition.md"),
                    "json": str(EXAMPLES / "edition.json"),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
