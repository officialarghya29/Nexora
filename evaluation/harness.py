"""Deterministic evaluation harness for clustering, verification and extraction conformance."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from app.core.config import Settings
from app.intelligence.extractor import ExtractionEngine
from app.intelligence.llm_provider import MockLLMProvider
from app.intelligence.verifier import VerificationEngine
from app.models.article import Article
from app.models.story import StoryCluster
from app.processing.deduplicator import cluster_articles
from evaluation.dataset import (
    CLUSTER_ARTICLES,
    EXTRACTION_CASES,
    VERIFICATION_CASES,
)

CATEGORY_MODELS = {
    "fundraising": "app.models.extraction:FundraisingStory",
    "talent_leadership": "app.models.extraction:TalentLeadershipStory",
    "startups_hiring": "app.models.extraction:StartupsHiringStory",
    "company_spotlight": "app.models.extraction:CompanySpotlightStory",
}


@dataclass
class ClusterMetrics:
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0
    true_negatives: int = 0

    @property
    def precision(self) -> float:
        denominator = self.true_positives + self.false_positives
        return self.true_positives / denominator if denominator else 0.0

    @property
    def recall(self) -> float:
        denominator = self.true_positives + self.false_negatives
        return self.true_positives / denominator if denominator else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "true_negatives": self.true_negatives,
        }


def build_cluster_articles() -> list[Article]:
    return [
        Article.create(
            title=item["title"],
            url=item["url"],
            source_name=item["source_name"],
            clean_text=item["text"],
        )
        for item in CLUSTER_ARTICLES
    ]


def evaluate_clustering() -> tuple[ClusterMetrics, list[str]]:
    """Pairwise precision/recall over the hand-labeled event labels."""
    articles = build_cluster_articles()
    clusters = cluster_articles(articles)
    predicted: dict[str, str] = {}
    for cluster in clusters:
        for article in cluster.articles:
            predicted[article.url] = cluster.cluster_id

    labels = {item["url"]: item["event"] for item in CLUSTER_ARTICLES}
    urls = [item["url"] for item in CLUSTER_ARTICLES]
    metrics = ClusterMetrics()
    errors: list[str] = []
    for left, right in combinations(urls, 2):
        same_prediction = predicted.get(left) == predicted.get(right)
        same_label = labels[left] == labels[right]
        if same_prediction and same_label:
            metrics.true_positives += 1
        elif same_prediction and not same_label:
            metrics.false_positives += 1
            errors.append(f"FALSE MERGE: {labels[left]} + {labels[right]}")
        elif not same_prediction and same_label:
            metrics.false_negatives += 1
            errors.append(f"MISSED MERGE: {labels[left]} / {labels[right]}")
        else:
            metrics.true_negatives += 1
    return metrics, errors


def _make_cluster(article_data: list[tuple[str, str, str]]) -> StoryCluster:
    articles = [
        Article.create(
            title=f"Source article {index + 1}",
            url=url,
            source_name=source_name,
            clean_text=text,
        )
        for index, (source_name, url, text) in enumerate(article_data)
    ]
    cluster = StoryCluster.create(articles)
    return cluster


def _make_story(payload: dict):
    from app.models import extraction as extraction_models

    model_name = CATEGORY_MODELS[payload["category"]].split(":")[1]
    model = getattr(extraction_models, model_name)
    data = dict(payload)
    data.setdefault("confidence", 0.9)
    return model(**data)


@dataclass
class VerificationMetrics:
    total: int = 0
    passed: int = 0
    cases: list[dict] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return self.passed / self.total if self.total else 0.0


def evaluate_verification() -> VerificationMetrics:
    engine = VerificationEngine()
    metrics = VerificationMetrics()
    for case in VERIFICATION_CASES:
        cluster = _make_cluster(case["articles"])
        story = _make_story(case["story"])
        report = engine.verify(story, cluster)
        expected_status = case["expected_status"]
        expected_review = case["expected_review"]
        passed = (
            str(report.status) == expected_status
            and report.needs_review is expected_review
        )
        metrics.total += 1
        metrics.passed += int(passed)
        metrics.cases.append(
            {
                "name": case["name"],
                "expected": {"status": expected_status, "needs_review": expected_review},
                "actual": {
                    "status": str(report.status),
                    "needs_review": report.needs_review,
                },
                "passed": passed,
            }
        )
    return metrics


@dataclass
class ExtractionMetrics:
    total: int = 0
    passed: int = 0
    cases: list[dict] = field(default_factory=list)

    @property
    def conformance(self) -> float:
        return self.passed / self.total if self.total else 0.0


async def evaluate_extraction(settings: Settings | None = None) -> ExtractionMetrics:
    """Validate recorded LLM responses through the real extraction/validation path."""
    settings = (settings or Settings(_env_file=None)).model_copy(
        update={"llm_provider": "mock", "llm_max_retries": 0}
    )
    metrics = ExtractionMetrics()
    for case in EXTRACTION_CASES:
        article_data = case["article"]
        article = Article.create(
            title=article_data["title"],
            url=article_data["url"],
            source_name="Evaluation Source",
            clean_text=article_data["text"],
        )
        cluster = StoryCluster.create([article])
        engine = ExtractionEngine(MockLLMProvider(case["response"]), settings)
        outcome = await engine.extract(cluster)
        expected = case["expected"]

        if expected["outcome"] == "rejected":
            passed = outcome.story is None and outcome.error is not None
        elif expected["outcome"] == "irrelevant":
            passed = outcome.story is None and str(outcome.relevance) == "irrelevant"
        else:
            passed = outcome.story is not None
            if passed:
                passed = str(outcome.story.category) == expected["category"]
                passed = passed and outcome.story.needs_review is expected["needs_review"]
                if expected.get("source_url"):
                    passed = passed and outcome.story.source_urls == [expected["source_url"]]

        metrics.total += 1
        metrics.passed += int(passed)
        metrics.cases.append(
            {
                "name": case["name"],
                "expected": expected,
                "actual": {
                    "outcome": (
                        "rejected"
                        if outcome.story is None and outcome.error
                        else "irrelevant"
                        if outcome.story is None
                        else "accepted"
                    ),
                    "category": str(outcome.story.category) if outcome.story else None,
                    "needs_review": outcome.story.needs_review if outcome.story else None,
                    "source_urls": outcome.story.source_urls if outcome.story else None,
                    "error": outcome.error,
                },
                "passed": passed,
            }
        )
    return metrics


def render_report(
    clustering: ClusterMetrics,
    cluster_errors: list[str],
    verification: VerificationMetrics,
    extraction: ExtractionMetrics,
    generated_at: str,
) -> str:
    lines = [
        "# Nexora Evaluation Report",
        "",
        f"Generated: {generated_at}",
        "",
        "This report is produced by `PYTHONPATH=. python scripts/evaluate.py`. The dataset is",
        "synthetic, hand-labeled and small. It measures pipeline behavior and serves as a",
        "regression benchmark; it is **not** a real-world model-quality benchmark.",
        "",
        "## Clustering (pairwise)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Precision | {clustering.precision:.3f} |",
        f"| Recall | {clustering.recall:.3f} |",
        f"| F1 | {clustering.f1:.3f} |",
        f"| True positives | {clustering.true_positives} |",
        f"| False positives | {clustering.false_positives} |",
        f"| False negatives | {clustering.false_negatives} |",
        f"| True negatives | {clustering.true_negatives} |",
        "",
    ]
    lines.extend(
        [f"- {error}" for error in cluster_errors] if cluster_errors else ["- No pairwise errors."]
    )
    lines += [
        "",
        "## Verification",
        "",
        f"Case accuracy: **{verification.passed}/{verification.total} "
        f"({verification.accuracy:.0%})**",
        "",
        "| Case | Expected | Actual | Pass |",
        "|---|---|---|---|",
    ]
    for case in verification.cases:
        expected = case["expected"]
        actual = case["actual"]
        lines.append(
            f"| {case['name']} | {expected['status']} / review={expected['needs_review']} "
            f"| {actual['status']} / review={actual['needs_review']} "
            f"| {'yes' if case['passed'] else 'NO'} |"
        )
    lines += [
        "",
        "## Extraction conformance (recorded LLM responses)",
        "",
        f"Cases passed: **{extraction.passed}/{extraction.total} "
        f"({extraction.conformance:.0%})**",
        "",
        "| Case | Result | Pass |",
        "|---|---|---|",
    ]
    for case in extraction.cases:
        lines.append(
            f"| {case['name']} | {case['actual']['outcome']} | "
            f"{'yes' if case['passed'] else 'NO'} |"
        )
    lines += [
        "",
        "## Scope and limitations",
        "",
        "- Clustering labels are synthetic and small (11 articles, 7 events).",
        "- Verification cases test deterministic grounding behavior, not retrieval.",
        "- Extraction conformance validates recorded responses through the real schema and",
        "  source-URL enforcement path; it does not measure an LLM's extraction quality.",
        "- No precision/recall should be inferred for live news beyond this benchmark.",
        "",
    ]
    return "\n".join(lines)


async def run_all() -> dict[str, Any]:
    from datetime import datetime, timezone
    from pathlib import Path

    clustering, cluster_errors = evaluate_clustering()
    verification = evaluate_verification()
    extraction = await evaluate_extraction()
    generated_at = datetime.now(timezone.utc).isoformat()
    report = render_report(
        clustering, cluster_errors, verification, extraction, generated_at
    )

    output_dir = Path(__file__).resolve().parent
    (output_dir / "report.md").write_text(report, encoding="utf-8")
    summary = {
        "generated_at": generated_at,
        "clustering": clustering.to_dict(),
        "clustering_errors": cluster_errors,
        "verification": {
            "accuracy": round(verification.accuracy, 4),
            "passed": verification.passed,
            "total": verification.total,
        },
        "extraction": {
            "conformance": round(extraction.conformance, 4),
            "passed": extraction.passed,
            "total": extraction.total,
        },
    }
    (output_dir / "report.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary
