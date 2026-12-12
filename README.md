<p align="center">
  <img src="docs/hero.jpg" alt="Nexora — many signals converging into one intelligence briefing" width="100%" />
</p>

<h1 align="center">NEXORA</h1>

<p align="center">
  <strong>Signal in. Intelligence out.</strong><br/>
  Multi-source news ingestion, event-level deduplication, grounded AI extraction,<br/>
  verified editorial digests, and a production FastAPI service.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.166-009688?logo=fastapi&logoColor=white" />
  <img alt="Pydantic" src="https://img.shields.io/badge/Pydantic-v2-E92063" />
  <img alt="SQLite" src="https://img.shields.io/badge/SQLite-persistent-003B57?logo=sqlite&logoColor=white" />
  <img alt="Tests" src="https://img.shields.io/badge/tests-140%20passed-22c55e" />
  <img alt="CI" src="https://github.com/officialarghya29/Nexora/actions/workflows/ci.yml/badge.svg" />
  <img alt="Benchmark" src="https://img.shields.io/badge/benchmark-100%25-22d3ee" />
  <img alt="Live model" src="https://img.shields.io/badge/live%20model-16%20stories-a78bfa" />
  <img alt="Docker" src="https://img.shields.io/badge/Docker-verified-2496ED?logo=docker&logoColor=white" />
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#the-intelligence-layer">Intelligence</a> ·
  <a href="#evaluation">Evaluation</a> ·
  <a href="#api">API</a> ·
  <a href="#docker">Docker</a>
</p>

---

> **The promise:** every published sentence traces back to a real source URL, and every
> unproven claim is visibly marked — or not published at all. The LLM extracts. The
> verifier decides what survives.

<table>
<tr>
<td align="center" width="25%">🛰️<br/><b>3 live sources</b><br/><sub>2 RSS + 1 HTML</sub></td>
<td align="center" width="25%">🧬<br/><b>5-stage dedup</b><br/><sub>event-level, explainable</sub></td>
<td align="center" width="25%">🛡️<br/><b>10/10 grounding</b><br/><sub>labeled verification cases</sub></td>
<td align="center" width="25%">⚡<br/><b>140 tests</b><br/><sub>no API key required</sub></td>
</tr>
</table>

## Contents

[Why Nexora](#why-nexora) · [Architecture](#architecture) · [Pipeline](#pipeline) ·
[Theory → practice](#the-intelligence-layer) · [Sources](#sources) · [Dedup](#deduplication) ·
[Extraction](#structured-extraction) · [Verification](#verification) · [Ranking](#ranking) ·
[Digest](#digest) · [Storage](#storage) · [API](#api) · [Observability](#observability) ·
[Docker](#docker) · [Evaluation](#evaluation) · [Live validation](#live-model-validation) ·
[Run ledger](#run-ledger) · [Test suite](#test-suite) · [Quickstart](#quickstart) ·
[Limitations](#limitations)

## Why Nexora

Technology news is a firehose of rewritten headlines, tracking links, syndicated copies and
the same funding round reported five times. Summarising that firehose with an LLM produces
confident fiction: invented valuations, imaginary investors, roles nobody held.

Nexora treats the LLM as a **parser with a strict schema**, not an authority:

1. Collect from independent sources, tolerating partial failure.
2. Canonicalize URLs and merge articles that describe the same event.
3. Force extraction into one of four validated categories.
4. Check every concrete claim against the collected text.
5. Filter for relevance and rank with explainable, verification-aware scores.
6. Publish Markdown + JSON from one validated Edition, then persist it transactionally.

| Requirement | Implementation | Evidence |
|---|---|---|
| ≥ 2 RSS/Atom + 1 HTML source | TechCrunch RSS, The Verge RSS, Tech.eu HTML | 28/28 live articles parsed |
| URL normalization | Tracking removal, host/path normalization, meaningful query preservation | Unit tests + pairwise benchmark |
| Story deduplication | Canonical URL → fingerprint → title → TF-IDF → event gate | 5 TP, 0 FP, 0 FN on labeled pairs |
| Four categories | Pydantic discriminated union, nulls for unknown facts | Schema tests + conformance suite |
| Fact grounding | Deterministic claim checks, conflict detection, review flags | 10/10 labeled cases |
| Filtering + ranking | Relevance threshold + weighted, verification-aware score | Ranking tests + explanations |
| Markdown + JSON | One Edition model, publisher consistency check | Output sync tests |
| SQLite persistence | Transactional publish, latest-only semantics | Restart tests (local + Docker) |
| Publishing API | `POST /editions/generate`, `GET /editions/latest` | API tests + live calls |
| Test suite | Fixtures + mocked HTTP + mocked LLM | 140 passed, zero credentials |

<img src="docs/chart-quality.svg" alt="Quality gates: clustering F1 100%, verification 100%, extraction conformance 100%" width="100%" />

## Architecture

```mermaid
flowchart TB
    subgraph S["Sources"]
        A["RSS · TechCrunch"]
        B["RSS · The Verge"]
        C["HTML · Tech.eu"]
    end

    A --> I["Ingestion orchestrator<br/>timeouts · retries · isolation"]
    B --> I
    C --> I

    I --> P["Processing<br/>clean · canonicalize · validate"]
    P --> D["Deduplication + clustering<br/>5 explainable stages"]
    D --> X["Structured extraction<br/>bounded concurrency"]
    X --> L["LLM adapter<br/>OpenAI-compatible or mock"]
    L --> V["Verification<br/>claims vs source text"]
    V --> R["Relevance + ranking"]
    R --> E["Edition contract"]
    E --> M["edition.md"]
    E --> J["edition.json"]
    E --> DB[("SQLite")]
    M --> API["FastAPI"]
    J --> API
    DB --> API
```

```mermaid
flowchart LR
    Q["Quality gates"] --> G1["No source failure kills the run"]
    Q --> G2["No LLM failure publishes a partial edition"]
    Q --> G3["No unverified claim becomes a confirmed fact"]
    Q --> G4["No duplicate story is published twice"]
    Q --> G5["No empty run invents content"]
```

## Pipeline

Each component has a typed contract and an explicit failure policy.

| Component | Responsibility | Contract | Failure behavior |
|---|---|---|---|
| Ingestion | Fetch feeds/pages concurrently | `ConnectorResult` → `Article[]` | Per-source error, run continues |
| Processing | Normalize text/URLs, re-validate | `Article[]` | Invalid records counted and dropped |
| Clustering | Merge articles about one event | `StoryCluster[]` + evidence | Unmatched articles stay separate |
| Extraction | Strict JSON per category | `ExtractionOutcome` | Retry, then skip; all-fail aborts publication |
| Verification | Ground claims in source text | `VerificationReport` | Unsupported claims flagged |
| Ranking | Relevant, explainable order | `RankedCandidate[]` | Low-relevance stories filtered |
| Digest | Build both outputs | `Edition` | Inconsistent outputs raise an error |
| Persistence | Publish atomically | `edition_id` | Run fails, previous edition preserved |

**Run statistics** are recorded for every execution: fetched, parsed, rejected, merged,
clusters, LLM requests/failures/retries, token usage (or `null`), estimated cost (or `null`),
stories extracted/published/flagged, per-source status, stage failures and duration.

## The intelligence layer

### Theory 1 — Grounding beats generation

A fact is only accepted if it can be found in the collected article text. For a claim `c`
and source text `t`, coverage is:

```text
coverage(c, t) = |tokens(c) ∩ tokens(t)| / |tokens(c)|
```

Names (company, person, investor) require full coverage. Prose-like fields (roles,
descriptions) accept partial coverage and are marked partially verified. Amounts are compared
numerically, so `$12M`, `$12 million` and `12m` are equivalent. A story is only `verified`
when every claim clears its threshold.

### Theory 2 — TF-IDF before embeddings

Embeddings are excellent at "same meaning", and terrible at "explain why these two articles
were merged". Nexora starts with deterministic, inspectable signals:

```text
cosine(A, B) = (A · B) / (‖A‖ · ‖B‖)
```

- Canonical URL equality → definite duplicate.
- SHA-256 content fingerprint → syndicated copy.
- Title Jaccard ≥ 0.82 + TF-IDF cosine ≥ 0.72 → same event.
- Event gate → shared event verbs and matching numbers, preventing same-company false merges.

Every merge stores its method, similarity and a sentence-level explanation. Embeddings can be
added later, but only behind a measured improvement on the evaluation set.

### Theory 3 — Recency has a half-life

News decays. Nexora models freshness as exponential decay with a 72-hour half-life:

```text
recency = 2^(-age_hours / 72)
```

The final score is a weighted sum multiplied by a verification factor:

```text
score = (Σ wᵢ · componentᵢ) × verification_multiplier
```

| Component | Weight | What it measures |
|---|---|---|
| Recency | 25% | How fresh the event is |
| Relevance | 25% | Technology/startup signal density |
| Signal quality | 25% | Category significance + verification strength |
| Corroboration | 15% | Distinct source domains covering the event |
| Completeness | 10% | Populated fields + summary substance |

| Verification status | Multiplier |
|---|---|
| verified | ×1.00 |
| partially verified | ×0.90 |
| unverified | ×0.75 |
| conflicting | ×0.60 |

This makes it structurally harder for an unverified story to outrank a verified one on
recency alone — and every score ships with its component breakdown.

### Theory 4 — Precision is a product decision

A false merge erases a second perspective. A missed merge spams the digest. Nexora optimizes
pairwise precision and recall explicitly:

```text
precision = TP / (TP + FP)     recall = TP / (TP + FN)
F1 = 2 · precision · recall / (precision + recall)
```

On the hand-labeled benchmark: **precision 1.000, recall 1.000, F1 1.000** (5 same-event pairs,
50 distinct pairs). Small and synthetic — a regression guard, not a marketing claim.

## Sources

Configured in [`config/sources.json`](config/sources.json), fully separate from connector code.

| Source | Type | URL | Parsing strategy |
|---|---|---|---|
| TechCrunch Startups | RSS | `techcrunch.com/category/startups/feed/` | feedparser + full-text enrichment |
| The Verge | RSS | `theverge.com/rss/index.xml` | feedparser + full-text enrichment |
| Tech.eu | HTML | `tech.eu` | listing selector → article fetch → `<article>` extraction |

Resilience details:

- Async HTTP with connect/read timeouts, bounded retries and exponential backoff.
- Per-source isolation: a 429 or 403 never stops the other sources.
- Malformed feed entries are rejected individually; a broken feed is reported, not fatal.
- Short RSS summaries can be enriched by fetching the article page.
- Relative URLs are resolved; navigation, ads, scripts, cookie banners and footers removed.
- The User-Agent is configurable; access restrictions are respected rather than bypassed.

## Deduplication

| # | Signal | Catches | Example |
|---|---|---|---|
| 1 | Canonical URL | Tracking variants, repeated feed entries | `?utm_source=rss` vs clean URL |
| 2 | Content fingerprint | Syndicated copies under new URLs | Same article on two hosts |
| 3 | Title similarity | Reordered/edited headlines | "raises $12M Series A" variants |
| 4 | TF-IDF cosine | Rewritten body text | Wire copy + outlet rewrite |
| 5 | Event gate | Same company, different event | Funding vs CTO appointment |

Clusters compare against the **representative article**, never chain article-to-article, which
prevents runaway transitive merges. Every original link survives into the output even when the
LLM cites only one source.

## Structured extraction

The provider layer is independent of any vendor:

- `OpenAICompatibleProvider` — configurable base URL, model, timeouts, retries, JSON response
  format, token usage.
- `MockLLMProvider` — deterministic and credential-free; drives tests, CI and offline samples.

Extraction runs with bounded concurrency (`LLM_CONCURRENCY`, default 3). Responses are parsed
(tolerating fences), validated against a discriminated Pydantic union, and retried on failure.
Provenance is never trusted to the model: source URLs are stamped from the collected cluster
before verification, so an omitted or invented citation cannot break or poison a story. A
single failure is skipped; **if every attempt fails, the edition is not published**.

| Category | Required core | Optional / nullable |
|---|---|---|
| `fundraising` | company, summary | round, amount, investors |
| `talent_leadership` | person, summary | previous_role, new_role |
| `startups_hiring` | company, summary | stage, notable_roles, apply URL |
| `company_spotlight` | company, what_they_do, why_it_matters | — |

Missing information is `null`. Extra keys are rejected. A story that fits no category is
returned as irrelevant rather than forced into one.

## Verification

| Status | Meaning | Publication treatment |
|---|---|---|
| `verified` | Every claim matched source text | Publishes normally |
| `partially_verified` | Some claims confirmed, some missing | Publishes with review warning |
| `unverified` | No sufficient support | Publishes only with explicit review flag |
| `conflicting` | Independent sources disagree | Review flag + conflict reason |

Verification checks company and person names, funding amounts and rounds, investors, previous
and new roles, hiring roles, employment stage and company descriptions. Amounts are compared
numerically across `$`, `€`, `£`, `M`, `billion` and plain numbers; series letters are compared
exactly (`Series C` cannot match `Series B`). Entity aliases handle `YC` ↔ `Y Combinator` and
`a16z` ↔ `Andreessen Horowitz`, while sentence punctuation no longer hides a name. Model
placeholders such as `Unknown` normalize to `null` instead of becoming facts. Copied text from
the same domain is not counted as independent corroboration. Unapproved source URLs force
`needs_review` even when the facts themselves check out.

## Ranking

Ranking happens **after** verification and **only on clustered stories**, so duplicates are
never ranked twice. Ties break on publication time; the top `MAX_DIGEST_STORIES` (default 25)
are selected. Each output story carries its total score, component breakdown, explanation and
verification status.

## Digest

One validated `Edition` object feeds both outputs. The publisher verifies that the Markdown and
JSON story-ID sets are identical before writing.

```markdown
## Fundraising

### NovaAI raises $12M Series A to expand its enterprise AI platform

**Company:** NovaAI
**Round:** Series A
**Amount:** $12M
**Investors:** Vertex Ventures, BrightPath Capital

NovaAI raised $12 million in Series A funding led by Vertex Ventures...

**Sources:** [techcrunch.com](...) ; [venturebeat.com](...)

*Verification: verified · confidence 1.00 · rank 0.828*
```

- `output/edition.md` + `output/edition.json` — latest edition
- `output/archive/<edition_id>/` — immutable copy
- `examples/edition.md|json` — reproducible offline sample (bundled fixtures, mock provider)

Unverified amounts appear as `$12M (unverified)`; review items carry an explicit callout with
the reason. Empty runs say so; they never fabricate filler stories.

## Storage

SQLite via SQLAlchemy 2, table `editions`: edition ID, title, timestamps, full validated
payload, statistics, Markdown, publication status. Persistence is transactional: the previous
edition is demoted and the new one published atomically. A failed run never reaches the
database, and `GET /editions/latest` always returns the last **successfully completed** edition.

## API

| Endpoint | Behavior |
|---|---|
| `POST /editions/generate` | Runs the complete pipeline, returns `201` + run summary |
| `GET /editions/latest` | Latest published edition with stories, claims, ranking, markdown |
| `GET /health` | Liveness + stored edition count |
| `GET /metrics` | Prometheus text metrics (process-local) |

Response headers include `X-Request-ID` and `X-Process-Time-Ms`. Errors are structured JSON
with explicit status codes; a failed generation returns `500` and does not publish.

<img src="docs/swagger.png" alt="Swagger UI of the running Nexora API" width="100%" />

```bash
curl -X POST http://127.0.0.1:8000/editions/generate
curl http://127.0.0.1:8000/editions/latest
curl http://127.0.0.1:8000/metrics
```

A real captured generate response (Docker run, mock provider):

```json
{
  "edition_id": "61e50b93fe8a4908bc03b9a0f69a7237",
  "status": "completed_empty",
  "items_fetched": 28,
  "items_parsed": 28,
  "total_clusters": 28,
  "stories_published": 0,
  "duration_seconds": 16.52,
  "warnings": []
}
```

Ingestion was real; extraction correctly refused to invent a story without a real model.

## Observability

`GET /metrics` exposes pipeline runs, empty runs, failures, fetched/published totals, LLM
requests and failures, last duration, HTTP totals and editions stored. Request middleware adds a
request ID and processing time to every response. Logs are structured JSON with event fields,
per-source outcomes and stage failures.

Production posture: bounded concurrency for ingestion and extraction, explicit retries, source
isolation, transactional writes, non-root container, healthcheck, graceful empty results, and
honest `null` for unavailable token/cost data.

## Docker

```bash
docker compose up --build
# or
docker build -t nexora .
docker run -p 8000:8000 -e LLM_PROVIDER=mock -v nexora-data:/app/data nexora
```

Verified on 2026-12-10 with Docker 29.10.1 and re-verified on 2026-12-12 with
Docker 29.10.2:

| Check | Result |
|---|---|
| Image build | success |
| Runtime user | `nexora` (non-root) |
| `/health` | `200` |
| `POST /editions/generate` | `201`, 28 fetched / 28 parsed |
| `/metrics` | live counters returned |
| Restart persistence | same edition ID after container restart |
| `docker compose config` | valid |

## Evaluation

The harness is reproducible:

```bash
python scripts/evaluate.py
```

It covers three things: pairwise event clustering, deterministic verification outcomes, and
extraction contract conformance using recorded LLM responses. Dataset: 11 articles / 7 events,
10 verification cases, 5 extraction cases. Full report: [`evaluation/report.md`](evaluation/report.md).

| Area | Metric | Result |
|---|---|---|
| Clustering | Precision / recall / F1 | **1.000 / 1.000 / 1.000** |
| Clustering | TP / FP / FN / TN | 5 / 0 / 0 / 50 |
| Verification | Labeled case accuracy | **10 / 10 (100%)** |
| Extraction conformance | Accepted / rejected / irrelevant correctness | **5 / 5 (100%)** |

<details>
<summary><b>Verification cases</b></summary>

| Case | Expected | Actual |
|---|---|---|
| Supported fundraising | verified, no review | verified, no review |
| Fabricated amount | partial, review | partial, review |
| Fabricated investor | partial, review | partial, review |
| Conflicting amounts | conflicting, review | conflicting, review |
| Stage mismatch (Series C vs B) | partial, review | partial, review |
| Supported hiring | verified, no review | verified, no review |
| Supported leadership move | verified, no review | verified, no review |
| Unsupported previous role | partial, review | partial, review |
| Fully unsupported person | unverified, review | unverified, review |
| Invented source URL | verified + review flag | verified + review flag |

</details>

**Scope:** synthetic, small and deterministic. It proves the pipeline's contracts and guards
against regressions. It does not establish real-world LLM extraction accuracy; a labeled live
corpus remains future work. The benchmark also exposed a real edge case: employment stage
`Series C` used to match text containing `Series B` because both contain "series". The matcher
now compares series letters exactly, and the case is locked into the suite.

## Live model validation

A full edition was produced with a real OpenAI-compatible provider, not a mock. The raw summary
is committed as [`evaluation/live_run_2026-12-10.json`](evaluation/live_run_2026-12-10.json);
the key and article bodies are intentionally absent.

| Signal | Measured result |
|---|---|
| Provider / model | OpenRouter · `openai/gpt-4o-mini` |
| Ingestion | 28 fetched, 28 parsed, 0 rejected across 3 sources |
| Extraction | 28 requests, **0 failures**, 0 retries |
| Published | **16 stories** — 14 fundraising, 2 company spotlight |
| Verification | **16 verified**, 0 partial, 0 review flags |
| Usage | 47,905 input + 2,418 output = 50,323 tokens |
| Estimated cost | **$0.008636** using configured per-token prices |
| Wall time | 40.85 s |

An initial live pass exposed a reliability bug: the model omitted `source_urls`, so 44 of 58
attempts were rejected and only one story published. The fix moved provenance stamping into the
collector and normalized category-wrapper responses; the clean rerun above recorded zero
failures. That first pass is preserved in the JSON record rather than hidden.

This is operational evidence, not a human fact-check: 16/16 means every extracted claim matched
the supplied article text under the lexical verifier. It is a single day's news and should be
repeated across providers, days and a labeled corpus before making accuracy claims.

<img src="docs/chart-funnel.svg" alt="Fixture funnel 6 → 5 → 3; live mock run 28 → 28 → 0; live OpenRouter run 28 → 28 → 16" width="100%" />

## Run ledger

Actual captured executions on 2026-12-10 (no synthetic metrics).

| Run | Sources | Fetched | Parsed | Rejected | Clusters | Merged | Published | Duration | Notes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Fixture digest (mock) | 2 | 6 | 6 | 0 | 5 | 1 | 3 | 0.019 s | 3 categories, 0 review |
| Live host (mock) | 3 | 28 | 28 | 0 | 28 | 0 | 0 | — | all sources succeeded |
| Docker live (mock) | 3 | 28 | 28 | 0 | 28 | 0 | 0 | 16.52 s | health + metrics + restart persistence |
| **Live OpenRouter (gpt-4o-mini)** | **3** | **28** | **28** | **0** | **28** | **0** | **16** | **40.85 s** | **16 verified, 0 review, 50,323 tokens, $0.008636** |
| Source-isolation run | 3 | 15 | 2 | 13 | 2 | 0 | 0 | 2.309 s | TechCrunch OK; VB 429; Crunchbase 403 |

Mock-provider runs publish nothing by design: they prove ingestion, clustering, error isolation,
API and persistence behavior without pretending to have model output. The live row is a real
model run against live sources; its full statistics are in the evaluation record.

## Test suite

```bash
pytest
ruff check .
```

Ruff runs the `E4`, `E7`, `E9`, `F` and `I` rules with a Python 3.11 target.
GitHub Actions runs `ruff check .` and `pytest` on every push and pull request, with no
credentials.

| Suite | File | Tests |
|---|---|---:|
| Unit | `test_models.py` | 22 |
| Unit | `test_similarity_dedup.py` | 13 |
| Unit | `test_ingestion.py` | 15 |
| Unit | `test_text_and_urls.py` | 11 |
| Unit | `test_extraction.py` | 14 |
| Unit | `test_verification.py` | 12 |
| Unit | `test_llm_provider.py` | 8 |
| Unit | `test_relevance_ranking.py` | 9 |
| Unit | `test_config.py` | 3 |
| Unit | `test_digest.py` | 7 |
| Unit | `test_repository.py` | 4 |
| Unit | `test_evaluation.py` | 3 |
| Integration | `test_edge_cases.py` | 12 |
| Integration | `test_api.py` | 4 |
| Integration | `test_pipeline.py` | 3 |
| **Total** | | **140** |

Latest results: **140 passed** in the primary environment in 7.19 s. One dependency
deprecation warning; no test requires a private key or live website.

<img src="docs/chart-tests.svg" alt="140 tests: 121 unit, 19 integration" width="100%" />

<details>
<summary><b>What the tests cover</b></summary>

- Article validation, stable IDs, UTC normalization, empty/invalid rejection.
- URL canonicalization, tracking removal, meaningful query preservation.
- Cleaning noise removal, tracking-link equivalence, content fingerprints.
- Exact, fingerprint, title, body and event-aware dedup; false-positive prevention.
- RSS/Atom/HTML parsing, malformed feeds, retries, timeouts, partial failures.
- Strict category schemas, invalid JSON, missing fields, invented URLs, retries.
- Fabricated amounts/investors, conflicting sources, unsupported roles, review flags.
- Relevance filtering, verification-aware ranking, explanations and completeness.
- Digest consistency, JSON serialization, publisher writes.
- Repository round trips, restart persistence, latest-only semantics, corrupt payloads.
- A rejected database write cannot replace the previous latest digest or its database record.
- OpenAI-compatible HTTP behavior, usage tokens, pricing, error and retry paths.
- Full pipeline, API 201/404/500, headers, metrics, empty runs, caps, DB failures.

</details>

## Quickstart

```bash
git clone https://github.com/officialarghya29/Nexora.git
cd Nexora

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dev.txt

cp .env.example .env               # optional; defaults work offline
pytest
uvicorn app.main:app --port 8000
```

Open <http://127.0.0.1:8000/docs>. The default `LLM_PROVIDER=mock` requires no credentials and
will not invent stories. For real extraction:

```dotenv
LLM_PROVIDER=openai
LLM_API_KEY=your-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
# optional, only for honest cost estimates
LLM_INPUT_PRICE_PER_1K=
LLM_OUTPUT_PRICE_PER_1K=
```

OpenRouter works through the same adapter:

```dotenv
LLM_PROVIDER=openai
LLM_API_KEY=sk-or-v1-...
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=openai/gpt-4o-mini
LLM_INPUT_PRICE_PER_1K=0.00015
LLM_OUTPUT_PRICE_PER_1K=0.0006
```

Useful commands:

```bash
python -m app.cli generate        # full pipeline (uses LLM_PROVIDER from .env)
python -m app.cli latest          # latest edition JSON
python scripts/evaluate.py
python scripts/build_examples.py
python scripts/build_charts.py
```

Key configuration: `DATABASE_URL`, `OUTPUT_DIR`, `SOURCES_FILE`, `HTTP_RETRIES`,
`INGESTION_CONCURRENCY`, `MAX_ARTICLES_PER_SOURCE`, `LLM_CONCURRENCY`,
`TITLE_SIMILARITY_THRESHOLD`, `TEXT_SIMILARITY_THRESHOLD`, `RELEVANCE_THRESHOLD`,
`MAX_DIGEST_STORIES`, and the five `WEIGHT_*` values. See [`.env.example`](.env.example).

## Data contracts

```mermaid
classDiagram
    class Article {
      id
      title
      url
      canonical_url
      published_at
      source_name
      clean_text
      content_hash
    }
    class StoryCluster {
      cluster_id
      primary_title
      source_urls
      merged_summary
      merge_evidence
    }
    class ExtractedStory {
      category
      headline
      summary
      source_urls
      confidence
      needs_review
    }
    class VerificationReport {
      status
      confidence
      claims
      review_reason
    }
    class Edition {
      edition_id
      generated_at
      sections
      total_stories
      generation_statistics
    }
    Article --> StoryCluster
    StoryCluster --> ExtractedStory
    ExtractedStory --> VerificationReport
    VerificationReport --> Edition
```

`Article` rejects empty titles/bodies and non-http(s) URLs, normalizes naive timestamps to UTC
and derives stable IDs from canonical URLs. `Edition` is the single source for both outputs.

## Repository map

```text
Nexora/
├── app/
│   ├── main.py                 FastAPI app, middleware, /metrics
│   ├── cli.py                  generate / latest commands
│   ├── api/                    routes + typed response schemas
│   ├── core/                   settings, JSON logs, errors, metrics
│   ├── models/                 Article, StoryCluster, extraction, verification, Edition
│   ├── ingestion/              RSS, Atom, HTML, HTTP, registry, orchestrator
│   ├── processing/             cleaning, URL normalization, similarity, dedup
│   ├── intelligence/           LLM adapter, prompts, extraction, verification, ranking
│   ├── pipeline/               typed stages + central orchestrator
│   ├── digest/                 Markdown, JSON, publisher
│   └── database/               SQLAlchemy models + repository
├── config/sources.json
├── evaluation/                 dataset, harness, reports, live run record
├── tests/                      140 unit + integration tests, RSS/HTML fixtures
├── examples/                   reproducible edition.md / edition.json
├── scripts/                    examples, evaluation, chart generation
├── docs/                       hero art, charts, genuine Swagger screenshot
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── requirements.txt / requirements-dev.txt
└── pyproject.toml
```

## Limitations

- **The live run is a single snapshot.** It proves the real provider path works end to end, not
  that extraction is universally accurate. News composition, model versions and prices change.
- **Verification is lexical, not human fact-checking.** It matches grounded claims but can still
  miss a nuanced falsehood or conservatively flag a heavy paraphrase.
- **Live sources drift.** Markup and bot policies change; blocked sources are reported, not
  bypassed. Selectors live in configuration.
- **The benchmark is synthetic and small.** 100% means "pipeline contract is correct on 11
  articles", not "state-of-the-art news clustering".
- **SQLite is single-writer.** Correct for this scope; Postgres is the next step for scale.
- **Metrics are process-local** and reset on restart. Uvicorn runs one worker by default.
- **Out of scope:** authentication, multi-tenancy, queues, React frontend, vector databases,
  and a recorded demo video.

## Roadmap

- Repeat live editions across days and providers, and grow a human-labeled live set for honest
  extraction precision/recall.
- Add per-source quality tracking so a degrading source is down-ranked before it reaches readers.
- Add embedding-based dedup only if it beats the lexical baseline on that set.
- Postgres + scheduled generation + email delivery adapter.
- OpenTelemetry traces and persistent metrics beyond one process.

## Demo checklist

1. Show the hero, architecture and real quality charts.
2. `pytest` → 140 passing, no keys.
3. Start the API, open Swagger, trigger generation.
4. Explain per-source ingestion stats and failure isolation.
5. Show dedup evidence in the run summary.
6. Inspect a published story: fields, sources, verification, ranking breakdown.
7. Compare `output/edition.md` and `output/edition.json`.
8. Show a `needs_review` example and why it was flagged.
9. Restart the API/container and show the same latest edition.
10. Run the evaluation harness and show the measured report.
11. Open the live-run record: 28 requests, 0 failures, 16 verified stories, cost and latency.
12. Close with limitations and the roadmap.

---

<p align="center"><sub>Built to make news explainable, not just summarised.</sub></p>
