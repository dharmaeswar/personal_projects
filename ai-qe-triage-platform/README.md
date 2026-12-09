# AI QE Triage Platform

An AI-powered quality-engineering platform for CI test failures: a RAG
pipeline over a known-fix knowledge base, deterministic embeddings with a
local vector store, rule-based failure classification, flakiness detection
over run history, grounded fix recommendations, and a CI gate that turns a
test run into a pass / needs-review / block verdict a pipeline step can
enforce.

Built for the Paramount — Senior Software Engineer, AI Tooling & Quality
Engineering Platforms application (req 1387432700): the JD asks for
AI-powered tooling and internal platforms, RAG pipelines, embeddings
systems, LLM-powered utilities, vector databases, LLM orchestration,
failure classification, flakiness detection, fix recommendations, and AI
integrated into CI/CD pipelines and automation frameworks. This project is
that platform, end to end, over seeded data.

## Honest notes

- **All data is synthetic and seeded.** No real repository, test suite,
  service, or failure is used. The 8 known-fix documents and the 6 CI runs
  (5 tests each) are invented.
- **No live LLM call is made.** Retrieval uses deterministic hashed
  embeddings (a stand-in for a real embedding model) and the triage draft
  is a template built only from retrieved documents — so a triage note
  never claims a fix that no retrieved document supports. A real embedding
  model plugs into `embed()` and a real LLM receives the exact context
  pack `build_prompt()` assembles.
- **No real vector database is used.** `VectorStore` is an in-memory store
  with cosine search and JSON persistence — the local stand-in for
  pgvector / Pinecone / Qdrant / FAISS. The `add` / `search` interface is
  what a real vector store would back.
- **No production CI system is claimed.** The gate consumes test results
  as plain dicts (the shape a JUnit/JSON report parser would produce) and
  emits a verdict, exit code, JSON payload, and text report.

## What it does

- **Embeddings** (`qe_triage/embeddings.py`) — deterministic hashed
  embeddings: each token hashes into a 1024-dim vector, L2-normalized, so
  identical texts embed identically and similar texts score high on
  cosine similarity. No model download, no network.
- **Vector store** (`qe_triage/vector_store.py`) — in-memory store over
  the known-fix knowledge base: add/search by cosine similarity with a
  0.10 minimum-score cutoff (a single shared hash bucket is noise, not a
  match), JSON save/load so an index survives a restart.
- **RAG pipeline** (`qe_triage/rag.py`) — for each failure, embed its test
  name + error signature, retrieve the closest known fixes, classify the
  failure, and draft a triage note citing only the retrieved documents.
  `build_prompt()` assembles the exact context pack a real LLM would get.
- **Failure classification** (`qe_triage/classifier.py`) — rule-based
  categories: flaky (passed on a neighboring run — checked first, because
  "fails sometimes" changes the fix), infra, timeout, assertion,
  dependency, config, unknown. Unmatched failures stay unknown, never
  guessed into a category.
- **Flakiness detection** (`qe_triage/flakiness.py`) — per-test pass/fail
  history over the run window; flake rate is the minority outcome's share.
  A test is flagged flaky at 5+ runs and a flake rate of 0.20 or higher.
- **Fix recommendations** (`qe_triage/recommender.py`) — the fix sentence
  quoted from the retrieved known-fix document, with its doc id and
  retrieval score. No retrieved match means "needs a human", not an
  invented fix.
- **CI gate** (`qe_triage/cicd.py`) — verdicts a pipeline step can
  enforce: PASS (exit 0), NEEDS_REVIEW (exit 1, flaky/infra only),
  BLOCK (exit 2, any assertion, dependency, config, or unknown failure),
  plus a JSON payload to post back and a text report for the log.

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q   # 45 tests
.venv/bin/python run_demo.py    # triages the latest seeded run, writes triage_report.json/.txt
```

## Results (seeded, reproducible)

Demo run over the latest seeded run (`run-106`, 5 tests, 6-run history):

- Gate verdict: **BLOCK (exit 2)** — 1 passed, 4 failed.
- Failures by category: config=1, flaky=2, unknown=1.
- Retrieval picks the right known fix for every failure:
  - checkout cache-miss NPE → KF-001 (score 0.558): add a null guard,
    fall back to the database price, then warm the cache.
  - payment retry timeout → KF-002 (score 0.204): replace the fixed
    sleep with exponential backoff and a 5 second deadline.
  - connection pool timeout → KF-003 (score 0.336): share one pool per
    worker, cap parallelism at 4, close connections in teardown.
  - missing SEARCH_API_KEY → KF-006 (score 0.363): add the key to CI
    secrets and fail fast with a named error when absent.
- Flakiness detection flags exactly the two intermittent tests:
  `test_payment_retry_sandbox` and `test_parallel_suite_pool`, each with
  a flake rate of 0.5 (3 fails / 6 runs). The checkout NPE fails all 6
  runs, so it is correctly NOT flagged flaky — it is a real regression.
- An unrelated failure ("Zebra quantum giraffe segmentation fault")
  retrieves nothing and the triage note says plainly that no known fix
  matches, instead of inventing one.
- Tests: **45 pytest tests, all passing**.

## Project structure

```
ai-qe-triage-platform/
├── qe_triage/
│   ├── __init__.py
│   ├── embeddings.py      # deterministic hashed embeddings + cosine
│   ├── vector_store.py    # in-memory vector store, JSON persistence
│   ├── corpus.py          # seeded known fixes + CI run history
│   ├── classifier.py      # rule-based failure classification
│   ├── flakiness.py       # flake-rate detection over run history
│   ├── recommender.py     # fix sentences quoted from retrieved docs
│   ├── rag.py             # retrieve + grounded triage drafts
│   └── cicd.py            # CI gate: verdict, exit code, reports
├── tests/                 # pytest suite (45 tests)
├── run_demo.py            # triages run-106, writes triage_report.json/.txt
├── triage_report.json     # demo output (seeded run)
├── triage_report.txt      # demo output (seeded run)
└── requirements.txt       # pytest only
```
