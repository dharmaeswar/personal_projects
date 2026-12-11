# Two-Tower Retrieval + Ranking Recommender with Offline Evaluation and Online Experiment Analysis

A retail personalization recommender built as an end-to-end portfolio project:
candidate retrieval with a two-tower model, a calibrated ranking model,
offline evaluation (champion vs. challenger), an online A/B experiment
analysis, and model-validation checks.

## Problem statement

A retail personalization team needs to show each shopper the products they
are most likely to click and buy. The system has two stages:

1. **Retrieval** — from a catalog of hundreds of items, find ~50 candidates
   per user quickly (two-tower embeddings + dot-product scoring).
2. **Ranking** — order those candidates by calibrated click/purchase
   probability using user, item, and behavioural features.

Offline metrics decide whether a challenger beats the popularity champion;
an online A/B analysis with CUPED variance reduction decides whether to
ship; validation gates (drift, data quality, offline/online consistency)
decide whether the model is safe to run at all.

## What it does

| Module | What it does |
|---|---|
| `recsys/data.py` | Seeded synthetic users, catalog, and impression/click/purchase logs; time-based train/val/test split; leakage-free history features |
| `recsys/retrieval.py` | Two-tower model (user tower + item tower), in-batch negatives, BCE loss, Adam updates, top-K retrieval |
| `recsys/ranking.py` | Logistic-regression ranker on embedding + behavioural features, Platt-scaled calibration |
| `recsys/evaluate.py` | Recall@10/50, precision@10, NDCG@10, hit rate; champion (popularity) vs. challenger (two-tower) |
| `recsys/experiment.py` | A/B simulation, CUPED variance reduction, Welch t-test, CIs, guardrails, sequential-monitoring note |
| `recsys/list_eval.py` | Rubric evaluation of LLM-generated list content: relevance vs. candidate set, saved-item coverage, duplication, safety hard-fail, hallucinated-item detection, and stability across repeated non-deterministic samples (mean + worst-case) |
| `recsys/validation.py` | Schema + data-quality gates with quarantine reasons, PSI drift, offline/online consistency |
| `run_demo.py` | End-to-end run that prints all of the above |

## How to run

```bash
python3 -m pytest -q        # run the test suite
python3 run_demo.py          # train on synthetic data and print results
```

Requires only `numpy`, `pandas`, `scipy`, and `pytest` (for tests).

## Honest notes

- **All data is synthetic**, generated with a fixed seed (42). No real
  users, no real purchases, no real company data, and no claim about any
  real company's system. This is a portfolio demonstration, not a
  production system.
- **PyTorch is not installed here**, so the two-tower model is implemented
  in NumPy. Each operation mirrors a PyTorch equivalent, named in
  `recsys/retrieval.py`: embedding lookup (`nn.Embedding`), dot-product
  scoring (`torch.matmul`), sigmoid + BCE loss (`BCEWithLogitsLoss`),
  Adam updates (`torch.optim.Adam`). The math is the same; the framework
  is a stand-in.
- The experiment is a **simulation** on synthetic users, not a real A/B
  test. The reported lift is whatever the simulation parameters produce.
- Metrics are computed on a 5-day synthetic test window. They show the
  pipeline works end to end; they are not evidence about a real catalog.

## Mapping to the Target Sr Applied Data Scientist — Personalization / RecSys role (R0000440807)

| JD duty (as understood from the posting) | Where this project shows it |
|---|---|
| Build retrieval models for personalization | `recsys/retrieval.py` — two-tower model with in-batch negatives |
| Build ranking models on retrieved candidates | `recsys/ranking.py` — feature-based ranker with calibration |
| Offline evaluation of recommender systems | `recsys/evaluate.py` — recall/NDCG/precision/hit rate, champion vs. challenger |
| Online experimentation and causal readouts | `recsys/experiment.py` — CUPED, Welch t-test, CIs, guardrails |
| Model validation, drift, and data-quality checks | `recsys/validation.py` — PSI, schema/quality gates, quarantine, consistency check |
| Leakage-free feature engineering on event logs | `recsys/data.py` — time-based splits, history features from past events only |
| Reproducible, tested code | `tests/` — pytest suite covering data, retrieval, ranking, metrics, experiment stats, validation |

## Update — Dec 11, 2026 (Amazon Lists Applied Scientist I, 10626301)

Added `recsys/list_eval.py` + `tests/test_list_eval.py`: an offline rubric
harness for LLM-generated list content — relevance against the customer's
candidate set, coverage of saved items, duplication penalty, a safety
hard-fail, hallucinated-item detection, and stability / worst-case scoring
across repeated samples of the same prompt (non-deterministic output
evaluation). Honest scope: synthetic inputs, a deterministic rubric — not a
trained LLM judge, not a production safety classifier, and no real Amazon
data or system.
