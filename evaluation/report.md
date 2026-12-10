# Nexora Evaluation Report

Generated: 2026-12-10T09:11:59.077699+00:00

This report is produced by `PYTHONPATH=. python scripts/evaluate.py`. The dataset is
synthetic, hand-labeled and small. It measures pipeline behavior and serves as a
regression benchmark; it is **not** a real-world model-quality benchmark.

## Clustering (pairwise)

| Metric | Value |
|---|---|
| Precision | 1.000 |
| Recall | 1.000 |
| F1 | 1.000 |
| True positives | 5 |
| False positives | 0 |
| False negatives | 0 |
| True negatives | 50 |

- No pairwise errors.

## Verification

Case accuracy: **10/10 (100%)**

| Case | Expected | Actual | Pass |
|---|---|---|---|
| supported fundraising | verified / review=False | verified / review=False | yes |
| fabricated amount | partially_verified / review=True | partially_verified / review=True | yes |
| fabricated investor | partially_verified / review=True | partially_verified / review=True | yes |
| conflicting amounts | conflicting / review=True | conflicting / review=True | yes |
| funding stage mismatch | partially_verified / review=True | partially_verified / review=True | yes |
| supported hiring | verified / review=False | verified / review=False | yes |
| supported leadership move | verified / review=False | verified / review=False | yes |
| unsupported previous role | partially_verified / review=True | partially_verified / review=True | yes |
| fully unsupported person | unverified / review=True | unverified / review=True | yes |
| invented source URL | verified / review=True | verified / review=True | yes |

## Extraction conformance (recorded LLM responses)

Cases passed: **5/5 (100%)**

| Case | Result | Pass |
|---|---|---|
| valid fundraising JSON | accepted | yes |
| valid leadership JSON | accepted | yes |
| missing required company | rejected | yes |
| irrelevant lifestyle story | irrelevant | yes |
| invented source URL is replaced and flagged | accepted | yes |

## Scope and limitations

- Clustering labels are synthetic and small (11 articles, 7 events).
- Verification cases test deterministic grounding behavior, not retrieval.
- Extraction conformance validates recorded responses through the real schema and
  source-URL enforcement path; it does not measure an LLM's extraction quality.
- No precision/recall should be inferred for live news beyond this benchmark.
