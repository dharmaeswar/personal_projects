# Agent Context Benchmark

A benchmark that measures whether an AI agent gets the *right context* for
multi-step knowledge work — not just the most keyword-similar text. The
question it answers is the one Notion Labs is built around: what does it
take to give an agent the context it needs to do real work, and how do
you prove a change made it better?

## The problem

Today's models can reason, but they do not know what a team knows: the
decision behind a project, the conversation that changed its direction,
or which document is still trustworthy. A keyword retriever hands the
agent the most similar text — often a stale meeting note or a low-trust
chat message that shares the right words but the wrong facts. The agent
then reasons correctly over the wrong context, and the multi-step task
fails silently.

## What it does

- **Corpus** (`context_bench/corpus.py`): a seeded synthetic knowledge
  base of 120 items across 6 work topics — design docs, recorded
  decisions, meeting notes and chat messages — each with a trust score
  (decisions most authoritative, messages least) and an age in days.
- **Tasks** (`context_bench/corpus.py`): 40 multi-step knowledge-work
  tasks, each needing 2–4 ground-truth context items, split 20 train /
  20 test. Needed items are biased to high-trust, fresh sources, so a
  retriever that ignores trust and freshness surfaces stale, low-trust
  distractors that share the same keywords.
- **Baseline** (`context_bench/retrieval.py`): keyword-only TF-IDF cosine
  retrieval, top-k context selection.
- **Learned ranker** (`context_bench/ranker.py`): a small logistic-regression
  model over keyword score, trust, freshness, and item kind (decision /
  doc), trained on the train tasks and used to re-rank the retriever's
  top candidates.
- **Evaluation** (`context_bench/evaluate.py`): recall@k, precision@k,
  task success (1 only when *every* needed item is selected), and mean
  trust of the selected context; bootstrap 95% CI on the recall gain and
  a McNemar test on paired task success.
- **Gate** (`context_bench/gates.py`): a ranker ships only if recall@k
  improves by at least 0.05 with no more than 0.02 precision regression.

## Results (seed 0, `python run_benchmark.py`, k=5, 20 held-out tasks)

| System | Recall@5 | Precision@5 | Task success | Mean trust |
| --- | --- | --- | --- | --- |
| Baseline (keyword-only) | 0.608 | 0.340 | 0.250 | 0.691 |
| Learned ranker | 0.825 | 0.480 | 0.500 | 0.846 |

Recall gain +0.217, 95% CI [+0.083, +0.346]. Task-success McNemar:
b=6, c=1, chi2=3.571, p=0.0588. Gate verdict: **SHIP** — recall rose
well past the +0.05 bar and precision improved too. Full numbers in
`benchmark_report.json` / `benchmark_report.txt`.

## Run it

```bash
pip install -r requirements.txt
python run_benchmark.py            # full pipeline, writes the reports
python -m pytest tests/ -q         # 21 tests
```

## Honesty limits

- The corpus, tasks and items are synthetic and seeded; no real team
  knowledge, document, or decision is used, and no real model is trained
  or fine-tuned here — the ranker is a small logistic-regression model
  over hand-built features, a stand-in for SFT/RL post-training.
- The benchmark demonstrates the *methodology* a research team needs:
  defining "better context" as complete, trustworthy, fresh selection;
  paired statistics before a change ships; and a regression gate. The
  absolute numbers are properties of this synthetic corpus, not a claim
  about any real agent or product.
- The McNemar p=0.0588 on 20 test tasks is suggestive, not decisive —
  which is why the report shows the bootstrap CI alongside it.

## Agent routing extension (Dec 13, 2026 — Equinix AI/ML Engineer JR-164771)

`context_bench/routing.py` adds the routing layer a production LLM agent
needs before retrieval: each request is routed to RAG search, a SQL tool,
an MCP-style action tool, or a direct answer, using weighted keyword
signals with a confidence score and a low-confidence fallback to grounded
RAG retrieval instead of guessing. Tool routes emit MCP-style
`{tool, arguments}` calls. `evaluate_routing` reports accuracy and
per-route precision/recall on labelled cases (demo set: 8/8 correct).
This is a deterministic offline stand-in for a learned/embedding router —
no LLM, embedding model, PyTorch model, or cloud service is called, and
no production LLM experience is claimed. Tests: 21 total
(`python -m pytest tests/ -q`), including 8 new routing tests.
