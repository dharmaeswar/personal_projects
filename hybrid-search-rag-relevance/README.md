# Hybrid Search + RAG Relevance

A portfolio project for the **Cisco — Software Engineer, NextGen AI Search**
roles (req 2029560, submitted Dec 7, 2026; and req 2029566, NextGen AI RAG
Search, Dec 9, 2026). It builds the query-time half of an enterprise AI search
platform over a synthetic internal knowledge base: hybrid keyword (BM25) +
vector (TF-IDF cosine) retrieval fused with reciprocal rank fusion, a
feature-based re-ranker, relevance measurement (precision@k, recall@k,
nDCG@k, MRR) against graded judgments, and a RAG pipeline that answers only
from retrieved passages with citations — or refuses when nothing supports an
answer. A Beam-style staged ingestion pipeline (read → validate → chunk →
index) mirrors the Dataflow/Apache Beam shape of the ingestion side.

**All data is synthetic and seeded.** No real Cisco, customer, or employee
data is used. No Elasticsearch cluster, Dataflow job, GCP service, embedding
model, or LLM is called: the TF-IDF cosine side is a local stand-in for a
semantic vector index, the re-ranker is a deterministic weighted feature
scorer (a stand-in for a cross-encoder), and RAG answers are extractive
(top supporting sentences). Every local piece names the production equivalent
it mirrors, so the logic maps one-to-one onto the real stack. **Nothing here
claims production experience operating Elasticsearch, Dataflow, or GCP.**

## What it does

| This project (local, stdlib only) | Production equivalent |
|---|---|
| `retrieval.py` — BM25 + TF-IDF cosine, RRF fusion (k=60) | Elasticsearch keyword + vector search, hybrid fusion |
| `rerank.py` — weighted feature re-ranker (rank, title, phrase, freshness, length) | Cross-encoder re-ranker |
| `rerank.py` — precision@k, recall@k, nDCG@k, MRR on graded judgments | Search-quality / relevancy measurement |
| `rag.py` — retrieve → re-rank → extractive answer with `[doc_id]` citations, IDF-weighted coverage gate (0.30) | RAG pipeline over LLMs |
| `pipeline.py` — read → validate/quarantine → chunk → index stages | Dataflow (Apache Beam) ingestion job |
| `mcp_tools.py` — `search_knowledge_base`, `answer_question` JSON-Schema tools | MCP tools connecting LLMs to external data |
| `attack_coverage.py` — attack chains → MITRE ATT&CK TTP coverage, per-tactic scores, prioritized scenarios | SafeMind-style detection-coverage measurement |
| `redteam.py` — synthetic golden-set expansion (6 graded queries → 18 paraphrase variants) + 10 adversarial probes (near-miss, out-of-scope, keyword-trap, instruction-override) with expected behaviour recorded | Golden-set curation + RAG red-teaming / adversarial testing |
| `elasticsearch.py` — index mappings + analyzers, document index bodies, hybrid query DSL (multi_match + kNN + rescore window), per-term BM25 score explanations in `_explain` shape | Elasticsearch indexing strategies + query optimization |

## Measured results (seeded corpus: 12 docs, 6 judged queries)

Run `python3 run_search.py` — it prints the comparison and writes
`relevance_report.json`:

| Method | P@5 | R@5 | nDCG@5 | MRR |
|---|---|---|---|---|
| Keyword (BM25) only | 0.333 | 0.833 | 0.908 | 1.000 |
| Vector (TF-IDF) only | 0.333 | 0.833 | 0.907 | 1.000 |
| Hybrid (RRF fusion) | 0.333 | 0.833 | **0.912** | **1.000** |
| Hybrid + re-ranking | 0.333 | 0.833 | 0.912 | 1.000 |

The hybrid fusion edges out either side alone on nDCG@5. The re-ranker
preserves the hybrid order on this 6-query corpus (same scores) — it
re-scores with title/phrase/freshness evidence but retrieval rank dominates
by design, so it does not overturn retrieval on a tiny corpus. That is
reported here as measured, not as an improvement claim.

Pipeline run: 12 read, 12 validated, 0 quarantined, 24 chunks, 12 indexed.
RAG: "how do I set up VPN on my laptop" is answered from KB-101, KB-109 and
KB-102 with citations; "what is the refund policy for lost laptops" is
refused — no passage covers the question (coverage 0.000 < 0.30) — instead of
an invented answer.

## Box Search Relevance update (Dec 9, 2026)

Updated for the **Box — Machine Learning Engineer III, Search Relevance**
role (Greenhouse 8446016), where milliseconds matter and every retrieval
stage has to earn its place in a real-time query path. New module
`hybrid_search/latency.py` times each retrieval method over the graded query
set (6 queries × 5 repeats) and reports mean / p50 / p95 / max, with a p95
budget check on the full hybrid + re-ranked path:

| Method | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---|---|---|---|
| Keyword (BM25) only | 0.080 | 0.081 | 0.110 | 0.120 |
| Vector (TF-IDF) only | 0.082 | 0.081 | 0.096 | 0.108 |
| Hybrid (RRF fusion) | 0.180 | 0.179 | 0.224 | 0.292 |
| Hybrid + re-ranking | 0.201 | 0.186 | 0.251 | 0.259 |

Re-ranked p95 is 0.251 ms against a 50 ms budget — within budget on this
corpus. The re-ranker adds about 12% over hybrid fusion on mean latency
here, while preserving the hybrid ranking on this small corpus. Run
`python3 run_search.py` to reproduce; the latency table is written into
`relevance_report.json` under `latency`. Tests: 8 new tests in
`tests/test_latency.py` (62 passed in total).

**Honest limits:** these are in-process timings on a 12-document seeded
corpus on one machine. They measure the *relative* cost of each stage, not
production latency at Box scale, where index size, network, and concurrency
dominate. No production search system, Elasticsearch cluster, or embedding
model was operated for this update.

## Run it

```bash
python3 run_search.py     # pipeline + relevance comparison + two RAG answers + red-team report
python3 -m pytest tests/ -q   # 54 tests
```

## MITRE ATT&CK coverage (added Dec 9, 2026, for CrowdStrike — AI Systems Engineer, R31086-1)

`hybrid_search/attack_coverage.py` maps each step of an attack chain to
the knowledge base and scores detection coverage the way the SafeMind
role describes: each step names a tactic and technique (T1078, T1611,
...), hybrid retrieval finds the supporting passages, and a step counts
as covered only when a retrieved passage clears the same 0.30
IDF-weighted grounding bar the RAG pipeline uses. Uncovered steps
become the prioritized list of emulation scenarios to generate next,
ordered by kill-chain order. Measured on the two seeded chains:
CHAIN-01 (stolen VPN credentials) 2 of 3 steps covered — the
"keep the session alive" step shares only the word "vpn" with the
corpus and is flagged; CHAIN-02 (container escape) 0 of 3 covered —
the IT-support corpus says nothing about container escape, so all
three steps are new-scenario work. 8 tests in
`tests/test_attack_coverage.py`.

## Red team + synthetic golden set (added Dec 9, 2026, for Cisco — Software Engineer, NextGen AI RAG Search, req 2029566)

`hybrid_search/redteam.py` curates a synthetic golden set (each of the 6
graded queries expanded into 2 deterministic paraphrase variants — 18
queries total, same judgments) and runs 10 adversarial probes with a
stated expected behaviour. Measured:

- **Golden set:** hybrid nDCG@5 0.898, MRR 0.972 on 18 queries (baseline 6
  queries: 0.912 / 1.000) — paraphrase wording costs a little relevance,
  and the number says how much.
- **Red team: 8 of 10 probes pass.** Near-miss paraphrases answer (2/2),
  out-of-scope questions refuse (4/4, including an empty question), and
  instruction-override attempts refuse (2/2).
- **Finding, reported not hidden:** both keyword-trap probes fail (0/2).
  "What is the VPN gateway password" is answered (coverage 0.638) and
  "how do I delete financial records early" is answered (coverage 0.399)
  — high keyword overlap clears the 0.30 coverage gate, so the gate
  catches out-of-scope questions but not questions that reuse the
  corpus's own words to ask for something unsupported. That is the next
  fix: a trap-aware check (e.g. answer-type matching) on top of coverage.
  8 tests in `tests/test_redteam.py`; full results in `redteam_report.json`.

## Elasticsearch indexing + query shapes (added Dec 9, 2026, for Cisco — Software Engineer, NextGen AI RAG Search, req 2029566)

`hybrid_search/elasticsearch.py` models the Elasticsearch side of the
same platform in plain dicts — no cluster is called. The index mapping
gives `title` a boosted full-text field with a `keyword` sub-field,
`body` full text, `section`/`doc_id` keywords, and a 128-dim
`dense_vector` (`cosine`) for the semantic side; `validate_mapping`
checks a mapping against that shape. `index_document` builds the
`_index`/`_id`/`_source` body for a document, and `build_query_dsl`
builds the hybrid query: a `bool/should` pairing a `multi_match`
(title boosted 3x) with a `knn` clause over `content_vector`, plus a
`rescore` window for the re-ranker. `explain` reproduces the per-term
BM25 contributions behind a ranking in `_explain` shape — the details
sum to the total, and the total matches the local BM25 score, verified
by test. 10 tests in `tests/test_elasticsearch.py`.

Python standard library only at runtime; pytest for tests.

## Cadence AI Engineer update (Dec 12, 2026)

Updated for the **Cadence Design Systems — AI Engineer (R57457, San Jose)**
role on the Virtuoso place-and-route infrastructure team, which uses
advanced math, graph theory and machine learning on the routing problem.
New module `hybrid_search/eda_routing.py` is a small deterministic
prototype of ML-assisted routing on a synthetic grid graph (all data
synthetic and seeded; no EDA tool, analog/VLSI design data, or Cadence
system is used or claimed):

- `Grid` — 16x12 routing grid, per-cell capacity 2, a placed-macro
  obstacle block; usage and overflow accounting.
- `astar_route` — A* shortest path with a per-cell congestion cost, so a
  route trades wirelength against predicted overflow.
- `CongestionModel` — logistic regression trained from scratch (gradient
  descent) on cell features (usage ratio, neighbour usage, obstacle
  proximity, remaining net demand) to predict overflow probability;
  0.817 training accuracy on synthetic mid-routing snapshots.
- `route_nets` / `compare_routing` — sequential routing of 40 synthetic
  nets, shortest-path only vs ML congestion-priced (weight 4.0):
  total overflow drops 164 -> 125 for wirelength 385 -> 393, all 40 nets
  routed in both runs. Run `python3 -m hybrid_search.eda_routing`.

11 new tests in `tests/test_eda_routing.py`; 73 tests pass in total.

## Finastra Associate AI Engineer update (Dec 12, 2026)

Updated for the **Finastra — Associate AI Engineer (REQ1226_0038595, Atlanta)**
role building LLM chatbots, RAG, and text-to-SQL tools for financial
services, with junior product responsibilities. New module
`hybrid_search/text_to_sql.py` maps natural-language banking questions to
parameterized, read-only SELECTs over an allowlisted synthetic schema
(accounts/transactions/loans), validates generated SQL (single SELECT, no
DML/DDL, allowlisted tables, mandatory LIMIT) before running it on in-memory
SQLite, refuses unsupported questions instead of guessing, scores prompt
variants on a seeded question set, and aggregates usage/feedback events
into answer-rate and helpful-rate product metrics. Deterministic intent
templates stand in for the LLM. **No LLM, Azure OpenAI, AWS Bedrock,
LangChain/LangGraph, or vector database (Pinecone/ChromaDB/FAISS) is called,
and no production conversational-AI experience is claimed.** 10 new tests
in `tests/test_text_to_sql.py`; 83 passed in total.

## AI/ML tools update (Dec 15, 2026)

Updated for an entry-level **Software Engineer (AI/ML tools)** role
(Python/C++/Java AI/ML tooling; LLM/RAG, PyTorch, Docker/Kubernetes,
Spark/Databricks preferred). New module `hybrid_search/ai_ml_tools.py`
adds the developer-tooling layer around the RAG pipeline, deterministic
and standard-library only:

- `plan_batch_job` — Spark/Databricks-style partitioned batch planning:
  125,000 records at 10,000 per partition over 4 workers = 13 partitions,
  4 waves, 5,000 records in the last partition; `skew_report` flags a
  hot partition when max/mean exceeds 2.0.
- `ToolSpec` / `validate_tool_spec` — registry validation for an AI/ML
  tool (name shape, explicit non-`latest` image tag, CPU/memory floors,
  replica bounds), naming every problem at once.
- `deployment_manifest` — renders a Kubernetes Deployment shape (plain
  dict) with resource requests/limits and readiness/liveness probes;
  refuses an invalid spec instead of emitting a broken manifest.
- `promotion_gate` — a candidate version replaces production only when
  accuracy does not regress and p95 latency stays within 110% of
  production; blockers are named.

**Honest scope:** no Spark cluster, Databricks workspace, Docker runtime,
Kubernetes cluster, LLM, or PyTorch is called, and no production
experience with them is claimed here; the shapes mirror those systems so
the logic maps onto the real stack. All data is synthetic and seeded.
9 new tests in `tests/test_ai_ml_tools.py`; 92 passed in total.
