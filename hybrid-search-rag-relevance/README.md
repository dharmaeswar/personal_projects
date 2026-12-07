# Hybrid Search + RAG Relevance

A portfolio project for the **Cisco — Software Engineer, NextGen AI Search**
role (req 2029560). It builds the query-time half of an enterprise AI search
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

## Run it

```bash
python3 run_search.py     # pipeline + relevance comparison + two RAG answers
python3 -m pytest tests/ -q   # 28 tests
```

Python standard library only at runtime; pytest for tests.
