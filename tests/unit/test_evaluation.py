"""Regression thresholds for the hand-labeled evaluation benchmark."""

from __future__ import annotations

from evaluation.harness import (
    evaluate_clustering,
    evaluate_extraction,
    evaluate_verification,
)


def test_clustering_benchmark_has_no_pairwise_errors():
    metrics, errors = evaluate_clustering()
    assert errors == []
    assert metrics.precision >= 0.99
    assert metrics.recall >= 0.99
    assert metrics.f1 >= 0.99
    assert metrics.true_negatives >= 40


def test_verification_benchmark_meets_accuracy_floor():
    metrics = evaluate_verification()
    failures = [case["name"] for case in metrics.cases if not case["passed"]]
    assert failures == []
    assert metrics.accuracy >= 0.99


async def test_extraction_conformance_benchmark():
    metrics = await evaluate_extraction()
    failures = [case["name"] for case in metrics.cases if not case["passed"]]
    assert failures == []
    assert metrics.conformance >= 0.99
