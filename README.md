# Nexora — Automated News Intelligence & Digest Pipeline

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.166-009688?logo=fastapi&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063)
![SQLite](https://img.shields.io/badge/Storage-SQLite-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/tests-111%20passed-brightgreen)

Nexora collects technology, startup, business and hiring news from multiple sources,
deduplicates it, extracts structured stories with an LLM, grounds every factual claim
against the collected source text, ranks what matters, and publishes a Markdown + JSON
edition through a persistent FastAPI service.

The LLM is an extraction component, **not** the source of truth. Unsupported or
conflicting claims are explicitly flagged for review rather than silently presented as
facts.

---

## Table of contents

1. [Overview](#1-overview)
2. [Problem statement](#2-problem-statement)
3. [Objectives](#3-objectives)
4. [Key features](#4-key-features)
5. [Architecture](#5-architecture)
6. [End-to-end workflow](#6-end-to-end-workflow)
7. [Technology stack](#7-technology-stack)
8. [Repository structure](#8-repository-structure)
9. [Data models](#9-data-models)
10. [Ingestion](#10-ingestion)
11. [Text cleaning and canonicalization](#11-text-cleaning-and-canonicalization)
12. [Deduplication and story clustering](#12-deduplication-and-story-clustering)
13. [LLM structured extraction](#13-llm-structured-extraction)
14. [Fact grounding and verification](#14-fact-grounding-and-verification)
15. [Relevance filtering and ranking](#15-relevance-filtering-and-ranking)
16. [Digest generation](#16-digest-generation)
17. [Database design](#17-database-design)
18. [API documentation](#18-api-documentation)
19. [Installation](#19-installation)
20. [Configuration](#20-configuration)
21. [Execution](#21-execution)
22. [Testing](#22-testing)
23. [Example outputs and actual run statistics](#23-example-outputs-and-actual-run-statistics)
24. [Limitations](#24-limitations)
25. [Future improvements](#25-future-improvements)
26. [Demo recording checklist](#26-demo-recording-checklist)

---

## 1. Overview

Nexora is a single integrated pipeline, not a collection of disconnected demos:

```text
3 sources ──► ingestion ──► cleaning ──► canonical URLs ──► dedup/clustering
          ──► LLM extraction ──► fact verification ──► relevance ──► ranking
          ──► edition.md + edition.json ──► SQLite ──► FastAPI
```

Everything is executable through `POST /editions/generate`, `python -m app.cli generate`,
or the Python API. Every stage has typed inputs/outputs and records honest run statistics.

---

## 2. Problem statement

Technology news arrives from many outlets, with tracking links, syndicated copies,
repeated headlines and articles about the same event. Manually triaging it is slow, and
asking an LLM to "summarise the news" invites hallucinated companies, amounts and roles.

Nexora solves this by:

- ingesting multiple sources independently (one failure never kills the run);
- merging duplicates while preserving every original source link;
- forcing the LLM into strict, category-specific JSON validated with Pydantic;
- checking extracted claims against the actual collected article text;
- ranking only relevant, deduplicated stories with explainable scores;
- publishing reproducible Markdown/JSON editions with full attribution.

---

## 3. Objectives

- Minimum three sources: at least two RSS/Atom feeds and one HTML news page.
- URL canonicalization, tracking-parameter removal and multi-stage deduplication.
- Structured extraction for four categories: fundraising, talent/leadership, startups
  hiring, company spotlight.
- Deterministic verification against source text, with review flags for unsupported or
  conflicting claims.
- Relevance filtering and weighted ranking based on recency, relevance, signal quality,
  corroboration and completeness.
- Markdown + JSON digests generated from one validated `Edition` model.
- SQLite persistence where only successful editions become "latest".
- A FastAPI publishing API with `POST /editions/generate` and `GET /editions/latest`.
- A deterministic automated test suite that needs no API keys.

---

## 4. Key features

| Area | Implementation |
|---|---|
| Sources | TechCrunch Startups (RSS), The Verge (RSS), Tech.eu (HTML) |
| Feed parsing | `feedparser`, tolerant of malformed entries, optional full-text enrichment |
| HTML extraction | Configurable per-source selectors + generic fallbacks, boilerplate removal |
| HTTP reliability | Timeouts, bounded retries/backoff, per-source isolation, retry counters |
| Text | Unicode/entity/whitespace normalization, nav/ad/cookie removal |
| URLs | Host lowercase, fragment removal, tracking-param removal, meaningful params kept |
| Dedup | Canonical URL → content fingerprint → title/text similarity → event-aware gate |
| Clustering | Representative comparison (no transitive chaining), evidence per merge |
| LLM | Provider-independent adapter, OpenAI-compatible implementation, mock provider |
| Validation | Discriminated Pydantic union per category, nulls for unknown facts |
| Grounding | Company/person/amount/round/investor/role checks, conflict detection |
| Ranking | Configurable weights, verification-aware, per-component explanations |
| Output | `edition.md` + `edition.json`, story-set consistency check |
| Storage | SQLAlchemy/SQLite, transactional publish, latest-edition retrieval |
| API | FastAPI + Swagger, typed response schemas, structured errors |
| Tests | 111 tests, fixtures, mocked HTTP and mocked LLM, no credentials required |

---

## 5. Architecture

```mermaid
flowchart TB
    subgraph Sources
        A[TechCrunch RSS]
        B[The Verge RSS]
        C[Tech.eu HTML]
    end

    A --> D[IngestionOrchestrator]
    B --> D
    C --> D

    D --> E[TextCleaner + URLNormalizer]
    E --> F[Article contracts]
    F --> G[Deduplicator / Clustering]
    G --> H[ExtractionEngine]
    H --> I[LLM provider adapter]
    I --> J[Pydantic category schemas]
    J --> K[VerificationEngine]
    K --> L[Relevance filter]
    L --> M[RankingEngine]
    M --> N[Edition model]
    N --> O[Markdown builder]
    N --> P[JSON builder]
    N --> Q[(SQLite editions)]
    O --> R[DigestPublisher]
    P --> R
    Q --> S[FastAPI /editions/*]
```

Design principles: clear module boundaries, validated data contracts, deterministic
processing where possible, and a single source of truth for both output formats.

---

## 6. End-to-end workflow

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant Pipeline
    participant Sources
    participant LLM
    participant DB

    Client->>API: POST /editions/generate
    API->>Pipeline: run()
    Pipeline->>Sources: fetch RSS + HTML (concurrent)
    Sources-->>Pipeline: Articles; failures isolated per source
    Pipeline->>Pipeline: clean, canonicalize, validate
    Pipeline->>Pipeline: deduplicate + cluster
    loop each cluster
        Pipeline->>LLM: strict extraction prompt
        LLM-->>Pipeline: JSON
        Pipeline->>Pipeline: validate + verify claims
    end
    Pipeline->>Pipeline: relevance filter, rank, select
    Pipeline->>Pipeline: build Edition, write md/json
    Pipeline->>DB: persist published edition
    API-->>Client: 201 + run summary
    Client->>API: GET /editions/latest
    API->>DB: read latest published edition
    API-->>Client: 200 + categorized stories + markdown
```

Failure policy: a failed source, a failed article, or a failed LLM call never crashes the
run. If **every** LLM attempt fails, the pipeline raises `PipelineError` and publishes
nothing. An empty (but valid) edition is produced gracefully when no story is eligible —
no content is invented to fill it.

---

## 7. Technology stack

- **Python 3.11+**, FastAPI, Uvicorn
- **Pydantic v2** + pydantic-settings for contracts and configuration
- **HTTPX** + feedparser + BeautifulSoup4/lxml
- **scikit-learn** TF-IDF and cosine similarity
- **SQLAlchemy 2** + SQLite
- **pytest**, pytest-asyncio, respx for HTTP mocking
- Markdown + Mermaid for documentation

No embeddings, vector database, message queue or multi-agent framework is used, because
the requirements do not justify them.

---

## 8. Repository structure

```text
Nexora/
├── app/
│   ├── main.py                    # FastAPI app factory
│   ├── cli.py                     # python -m app.cli generate|latest
│   ├── api/
│   │   ├── routes/editions.py     # POST /editions/generate, GET /editions/latest
│   │   └── schemas/editions.py    # typed API responses
│   ├── core/
│   │   ├── config.py              # env-driven Settings
│   │   ├── logging.py             # structured JSON logging
│   │   └── exceptions.py          # explicit error hierarchy
│   ├── models/
│   │   ├── article.py             # Article + stable identifiers
│   │   ├── story.py               # StoryCluster + merge evidence
│   │   ├── extraction.py          # 4 discriminated category schemas
│   │   ├── verification.py        # claims + verification statuses
│   │   └── edition.py             # Edition + statistics
│   ├── ingestion/
│   │   ├── base.py                # connector interface + source config
│   │   ├── rss_connector.py       # RSS + Atom (+ full-text enrichment)
│   │   ├── html_connector.py      # HTML listing + article pages
│   │   ├── html_extract.py        # shared extraction helpers
│   │   ├── http.py                # timeouts, retries, user agent
│   │   ├── source_registry.py     # sources.json loader
│   │   └── orchestrator.py        # concurrent, isolated ingestion
│   ├── processing/
│   │   ├── text_cleaner.py
│   │   ├── url_normalizer.py
│   │   ├── similarity.py
│   │   └── deduplicator.py
│   ├── intelligence/
│   │   ├── llm_provider.py        # provider abstraction + mock
│   │   ├── prompts.py             # strict grounding prompt
│   │   ├── extractor.py           # retries + schema validation
│   │   ├── verifier.py            # deterministic claim grounding
│   │   ├── relevance.py
│   │   └── ranking.py
│   ├── pipeline/
│   │   ├── stages.py              # typed stage contracts + edition assembly
│   │   └── orchestrator.py        # full pipeline + statistics
│   ├── digest/
│   │   ├── markdown_builder.py
│   │   ├── json_builder.py
│   │   └── publisher.py
│   └── database/repository.py     # SQLAlchemy models + repository
├── config/sources.json
├── tests/
│   ├── fixtures/rss/              # valid, Atom, malformed, duplicates
│   ├── fixtures/html/             # listing, article, noise, short page
│   ├── unit/                      # 94 tests
│   └── integration/               # 17 tests
├── examples/edition.md|json       # reproducible offline sample
├── scripts/build_examples.py
├── docs/swagger.png               # genuine screenshot of the running API
├── .env.example
├── requirements.txt / requirements-dev.txt
├── pyproject.toml
└── README.md
```

---

## 9. Data models

All components communicate through validated Pydantic models. Invalid data is rejected at
the boundary instead of propagating silently.

### Article

`id` (stable hash of canonical URL), `title`, `url` (original, preserved), `canonical_url`,
`published_at` (UTC or null), `source_name`, `clean_text`, `fetched_at`, `content_hash`.
Empty titles/bodies and non-http(s) URLs are rejected; naive timestamps are normalized to UTC.

### StoryCluster

`cluster_id`, `primary_title`, `articles`, `source_urls`, `merged_summary`, `created_at`,
`merge_evidence[]` (method, article IDs, similarity, explanation). A cluster preserves every
article and every original link.

### Extraction contracts

All stories share `headline`, `summary`, `source_urls`, `verification_status`, `confidence`,
`needs_review`, `review_reason`, and are discriminated by `category`:

| Category | Required fields | Nullable/list fields |
|---|---|---|
| `fundraising` | `company`, `summary` | `round`, `amount`, `investors` |
| `talent_leadership` | `person`, `summary` | `previous_role`, `new_role` |
| `startups_hiring` | `company`, `summary` | `stage`, `notable_roles`, `apply_or_source_url` |
| `company_spotlight` | `company`, `what_they_do`, `why_it_matters` | — |

### Verification

`ClaimVerification`: `claim`, `claim_type`, `source_url`, `evidence`, `verification_status`,
`confidence`, `review_reason`, `corroborating_sources`, `checked_at`.

Statuses: `verified`, `partially_verified`, `unverified`, `conflicting`.

### Edition

`edition_id`, `title`, `generated_at`, `publication_date`, sectioned stories, totals,
`source_count`, and `generation_statistics`. The edition is the **single source** for both
Markdown and JSON.

---

## 10. Ingestion

Configured in [`config/sources.json`](config/sources.json), separate from connector code:

| Source | Type | URL |
|---|---|---|
| TechCrunch Startups | RSS | `https://techcrunch.com/category/startups/feed/` |
| The Verge | RSS | `https://www.theverge.com/rss/index.xml` |
| Tech.eu | HTML | `https://tech.eu/` |

- **RSS/Atom:** feedparser, title/link/date/content extraction, HTML cleanup, per-entry
  rejection, malformed-feed detection. Optional `fetch_full_text` enriches short summaries
  by fetching the article page.
- **HTML:** listing page → configurable link selector/pattern → concurrent article fetches →
  `<article>/<main>` extraction with fallbacks → nav/ads/footer/script removal → relative URL
  resolution. Per-source selectors are required because sites differ.
- **HTTP:** explicit timeouts, `http_retries` with exponential backoff, 429/5xx handling,
  configured User-Agent, retry counting, per-source error capture.
- **Isolation:** connectors run concurrently; one 403/429 cannot stop another source.

---

## 11. Text cleaning and canonicalization

Cleaning removes scripts, styles, navigation, footers, asides, cookie/subscription lines and
collapses whitespace — while preserving numbers, names, dates and paragraphs used by
verification.

URL canonicalization:

- lowercase scheme/host, drop fragments/default ports
- strip `utm_*`, `fbclid`, `gclid`, `mc_*` and other known tracking parameters
- sort remaining query parameters, keep meaningful ones (e.g. `?p=123`)
- normalize trailing slashes and index files
- store the original URL separately on every article

Content fingerprints are derived from normalized title + body for exact duplicate detection.

---

## 12. Deduplication and story clustering

Five explainable stages:

1. **Canonical URL equality** — catches tracking variants and repeated feed entries.
2. **Content fingerprint** — catches syndicated copies under different URLs.
3. **Title similarity** — token Jaccard over significant title words.
4. **Body similarity** — TF-IDF cosine similarity (configurable threshold, default 0.72).
5. **Event-aware gate** — requires shared event keywords and either matching numbers or
   strong title similarity; prevents "same company, different event" merges.

Merges are compared against the cluster representative only, avoiding aggressive transitive
chaining. Every merge stores method, article IDs, similarity and a human-readable explanation.
All original source links remain attached to the cluster and the published edition.

---

## 13. LLM structured extraction

`LLMProvider` is an abstraction with two implementations:

- `OpenAICompatibleProvider` — configurable base URL/model, JSON response format, retries,
  timeouts, token usage tracking.
- `MockLLMProvider` — deterministic, credential-free; used by all tests and offline samples.

The prompt explicitly forbids invention and requires `null` for unknown facts. Responses are
parsed (fences tolerated), validated against the discriminated union, optionally retried with
the validation error, and rejected if malformed. Source URLs not present in the cluster are
replaced and flagged. One failure never crashes the pipeline; if all attempts fail, no edition
is published.

---

## 14. Fact grounding and verification

For every extracted story, concrete claims are checked against the collected article text:

- company/person/investor names (full normalized token coverage required)
- funding amounts (normalized `$12M` ≈ `$12 million`, numeric comparison)
- funding rounds (`Series A` vs `Series B`)
- previous/new roles and hiring roles (token coverage thresholds)
- company descriptions
- conflicting amounts across independent articles

Statuses aggregate to `verified`, `partially_verified`, `unverified` or `conflicting`.
Anything not fully verified is marked `needs_review=true`, carries a reason, and is visibly
flagged in the Markdown digest; unverified amounts are labelled `(unverified)`. Copied text
from the same domain is not counted as independent corroboration.

---

## 15. Relevance filtering and ranking

Stories below the relevance threshold are removed rather than forced into a category.

Ranking weights are configurable (defaults):

| Component | Weight |
|---|---|
| Recency | 25% |
| Relevance | 25% |
| Signal quality (category + verification) | 25% |
| Source corroboration | 15% |
| Information completeness | 10% |

Weights are normalized at runtime. Verification additionally acts as a multiplier
(verified ×1.0, partial ×0.9, unverified ×0.75, conflicting ×0.6), so an unverified story
cannot win on recency/popularity alone. Every score includes a breakdown and explanation.

---

## 16. Digest generation

Both outputs are built from the same validated `Edition` object, and the publisher verifies
that the story-ID sets match before writing:

- `output/edition.md` + `output/edition.json` (latest)
- `output/archive/<edition_id>/edition.md|json` (immutable copy)

The Markdown digest contains an introduction, the four category sections with only populated
sections shown, per-story facts, original source links, verification/confidence/rank, explicit
review warnings, and a closing note. The JSON contains categorized stories, extracted fields,
source URLs, verification details, claims, ranking breakdown and generation statistics.

---

## 17. Database design

SQLite via SQLAlchemy 2.

Table `editions`:

| Column | Purpose |
|---|---|
| `edition_id` | unique public identifier |
| `title`, `generated_at`, `publication_date` | metadata |
| `payload_json` | complete validated edition |
| `statistics_json` | run statistics |
| `markdown` | published Markdown |
| `status`, `is_published` | publication state |
| `created_at` | insertion time |

`save_edition` runs in one transaction: previous editions are demoted and the new edition is
published atomically. Failed runs never reach persistence. Edits and reads go through
`EditionRepository`.

---

## 18. API documentation

Genuine screenshot of the running application:

![Swagger UI](docs/swagger.png)

### `POST /editions/generate` → `201 Created`

Runs ingestion → cleaning → dedup → extraction → verification → filtering → ranking →
digest → persistence, and returns a run summary.

```bash
curl -X POST http://127.0.0.1:8000/editions/generate
```

```json
{
  "edition_id": "052ee0ec48a44cbe86db4dd6c5d57e81",
  "status": "completed_empty",
  "generated_at": "2026-12-10T08:01:36.739104Z",
  "items_fetched": 15,
  "items_parsed": 2,
  "duplicates_merged": 0,
  "total_clusters": 2,
  "stories_extracted": 0,
  "stories_published": 0,
  "stories_requiring_review": 0,
  "duration_seconds": 2.309,
  "statistics": { "...": "full per-source and LLM statistics" },
  "markdown_path": "output/archive/052ee.../edition.md",
  "json_path": "output/archive/052ee.../edition.json",
  "warnings": []
}
```

That example is a real run with `LLM_PROVIDER=mock` (default): ingestion ran, extraction
correctly declined to publish unverified stories. Configure a real provider to publish news.

### `GET /editions/latest` → `200 OK`

Returns the most recently published edition with categories, stories, sources, verification,
ranking and markdown. Returns structured `404 NotFound` before the first successful edition.

### `GET /health` → `200 OK`

```json
{"status": "ok", "app": "Nexora", "editions_stored": 1}
```

Swagger UI: `http://127.0.0.1:8000/docs`.

---

## 19. Installation

Requirements: Python 3.11+ (verified on 3.12.3), Git, internet for live sources.

```bash
git clone https://github.com/officialarghya29/Nexora.git
cd Nexora

python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate

pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dev.txt  # only needed for tests
```

Optional editable install:

```bash
pip install -e ".[dev]"
```

---

## 20. Configuration

```bash
cp .env.example .env
```

Defaults run fully offline with `LLM_PROVIDER=mock` (no credentials required, tests rely on
this). For real extraction:

```dotenv
LLM_PROVIDER=openai
LLM_API_KEY=your-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
# Optional, only used for honest cost estimates:
LLM_INPUT_PRICE_PER_1K=
LLM_OUTPUT_PRICE_PER_1K=
```

Other important variables: `DATABASE_URL`, `OUTPUT_DIR`, `SOURCES_FILE`, `HTTP_RETRIES`,
`HTTP_TIMEOUT_SECONDS`, `INGESTION_CONCURRENCY`, `TITLE_SIMILARITY_THRESHOLD`,
`TEXT_SIMILARITY_THRESHOLD`, `RELEVANCE_THRESHOLD`, `MAX_DIGEST_STORIES`, and the five
`WEIGHT_*` ranking weights. See [`.env.example`](.env.example) for the complete list.

> `.env` is gitignored. Never commit API keys.

---

## 21. Execution

### API server

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Swagger: <http://127.0.0.1:8000/docs>
- Generate: `curl -X POST http://127.0.0.1:8000/editions/generate`
- Latest: `curl http://127.0.0.1:8000/editions/latest`

### CLI

```bash
python -m app.cli generate             # uses configured sources + provider
python -m app.cli generate --provider mock
python -m app.cli latest               # prints latest edition JSON
```

### Offline sample edition

```bash
PYTHONPATH=. python scripts/build_examples.py
```

Uses bundled RSS fixtures + `MockLLMProvider`; writes `examples/edition.md|json`.

---

## 22. Testing

```bash
pytest
# or
pytest -v
pytest tests/unit
pytest tests/integration
```

Actual result on 2026-12-10 (Python 3.12.3):

```text
111 passed, 1 warning in 2.34s
```

| Suite | File | Tests |
|---|---|---|
| Unit | `test_models.py` | 22 |
| Unit | `test_text_and_urls.py` | 11 |
| Unit | `test_similarity_dedup.py` | 12 |
| Unit | `test_ingestion.py` | 11 |
| Unit | `test_extraction.py` | 10 |
| Unit | `test_verification.py` | 9 |
| Unit | `test_relevance_ranking.py` | 8 |
| Unit | `test_digest.py` | 7 |
| Unit | `test_repository.py` | 4 |
| Integration | `test_pipeline.py` | 3 |
| Integration | `test_api.py` | 4 |
| Integration | `test_edge_cases.py` | 10 |

Coverage includes: tracking-URL dedup, false-positive prevention, malformed feeds, HTTP
errors/timeouts/retries, HTML noise removal, invalid LLM JSON and missing fields, invented
source URLs, fabricated amounts/investors, conflicting sources, relevance filtering,
verification-aware ranking, output synchronization, restart-safe persistence, empty runs,
partial source failures, all-LLM-failure blocking, and API 201/404/500 behavior.

Tests use saved fixtures, mocked HTTP (`respx`) and a mocked LLM; **no private API key and no
live website is required**.

---

## 23. Example outputs and actual run statistics

Committed samples: [`examples/edition.md`](examples/edition.md) and
[`examples/edition.json`](examples/edition.json). They are generated reproducibly from the
bundled fixtures with `MockLLMProvider` (fictional demo companies) — not live news.

Sample run (2026-12-10, mock provider, fixture articles):

| Metric | Value |
|---|---|
| Items fetched / parsed | 6 / 6 |
| Items rejected | 0 |
| Duplicates merged | 1 |
| Unique clusters | 5 |
| LLM requests / failures | 5 / 0 |
| Stories extracted / published | 3 / 3 |
| Verified / partial / unverified / conflicting | 3 / 0 / 0 / 0 |
| Flagged for review | 0 |
| Duration | 0.019 s |
| Token usage / cost | unavailable (`null`) — mock has no usage data |

Live ingestion check (real network, `LLM_PROVIDER=mock`, 2026-12-10):

| Source | Status | Parsed | Rejected | Error |
|---|---|---|---|---|
| TechCrunch Startups | success | 12 | 0 | — |
| The Verge | success | 10 | 0 | — |
| Tech.eu | success | 6 | 0 | — |
| **Total** | — | **28** | **0** | 28 clusters, 0 published (mock extraction) |

An earlier run also demonstrated graceful partial failure: TechCrunch succeeded while
VentureBeat returned HTTP 429 and Crunchbase returned HTTP 403; the edition still completed
and reported both errors explicitly.

---

## 24. Limitations

- **Mock provider is the default.** Without `LLM_API_KEY`, `POST /editions/generate` publishes
  an empty edition with real ingestion statistics. This is intentional honesty, not a bug.
- **Live scraping is best-effort.** Site markup and bot policies change; selectors are
  configurable in `config/sources.json`. Some outlets (e.g. Cloudflare-protected article
  pages) may return 403 even when their listing page is reachable; the pipeline reports this
  per source.
- **Deduplication uses lexical TF-IDF.** Heavily paraphrased duplicates may remain separate;
  embeddings/vector search were deliberately excluded.
- **Verification is deterministic and conservative.** Paraphrased roles or descriptions can be
  flagged for review even when substantively true (false negatives preferred over accepting
  unverified claims).
- **No ground-truth news benchmark.** Tests use synthetic fixtures and mocked LLM responses,
  so precision/recall on real-world data is not measured here.
- **Token usage/cost is `null` for mock runs.** Pricing must be configured to produce
  estimates; nothing is invented.
- **No authentication, multi-tenancy, queues, or frontend** — explicitly out of scope.
- **No demo video is committed.** The checklist below supports recording one.

---

## 25. Future improvements

- Add a small labeled evaluation set to measure clustering and extraction precision/recall.
- Optional embedding-based semantic dedup behind a measured threshold.
- Persist per-article provenance and verification history across editions.
- Add rate-limit-aware scheduling and caching per source.
- Add PDF/HTML newsletter rendering and an email delivery adapter.
- Add OpenTelemetry traces/metrics and a `/metrics` endpoint.
- Add Docker Compose for one-command deployment.

---

## 26. Demo recording checklist

1. Show the repository tree and README architecture diagrams.
2. `pip install -r requirements.txt` and `pytest` — show 111 passing tests.
3. Start `uvicorn app.main:app --port 8000`, open `/docs`.
4. Set a real `LLM_API_KEY` (or explain the mock mode) and trigger
   `POST /editions/generate` from Swagger.
5. Walk through ingestion statistics and per-source status.
6. Show duplicate merging in the run summary.
7. Open `GET /editions/latest` and inspect a categorized story with source URLs.
8. Open `output/edition.md` and `output/edition.json` side by side.
9. Show a `needs_review` story and explain the verification checks.
10. Restart Uvicorn, call `GET /editions/latest` again, and show the same edition persisted.
11. Finish with limitations and next steps.

---

Built with a foundation-first approach: contracts → components → integration → tests →
verification. Every claim in this README corresponds to code or an observed run in this
repository.
