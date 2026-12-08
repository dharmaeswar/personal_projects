# Document Intelligence Pipeline

A production-shaped document understanding pipeline: visually rich
documents (PDF-style pages of layout blocks) become machine-readable
structured facts, tables and a searchable index — with evaluation,
versioning and a serving API around the whole lifecycle.

Built as a portfolio project for the **S&P Global / Kensho — Machine
Learning Engineer II, Document Intelligence (Req 332921)** application,
then extended for the **Workday — Machine Learning Engineer III, Document
Intelligence (Req JR-0107515)** application with entity resolution and
document classification — the two core features of Workday's Document
Intelligence Platform as a Service (generic entity extraction, entity
resolution, document classification). Extended again Dec 8, 2026 for
the **Tower Research Capital — AI Data Engineer (Greenhouse 8446984)**
application with a discrepancy-investigation agent and an
expert-decision evaluation dataset: agents that investigate conflicting
extracted values across sources, reconcile them with source
traceability, and score those decisions against expert judgment.
All documents are synthetic and seeded. No real company filings,
invoices or reports are used, and nothing here is a claim about any real
system.

## The problem

Financial documents are visually rich: titles, headings, tables,
figures and footnotes arranged on a page, not plain text. Turning them
into machine-readable data means solving layout (what is each region?),
extraction (which facts, with what confidence?) and retrieval (find the
right document fast) — then running all of it as a versioned,
evaluated, production pipeline instead of a one-off script.

## What it does

- **Layout segmentation** (`docintel/layout.py`) — the detection stage:
  every visual block is labeled title / heading / paragraph / table /
  figure caption / footer with a confidence, and blocks are returned in
  reading order. A learned detector (ViT / DETR-style) plugs into the
  same `detect_blocks` interface and returns the same labeled boxes.
- **Field extraction** (`docintel/extraction.py`) — company, ticker,
  report date, revenue, net income, EPS and period, each with a
  confidence and its source block. Tables are the authoritative source
  for money fields. Extraction never invents a value: a field with no
  match is reported missing, and low-confidence fields go to review.
- **Entity resolution** (`docintel/resolution.py`) — links extracted
  company mentions to one canonical entity across documents: same
  ticker, or strong name similarity (token Jaccard + edit similarity
  on suffix-stripped names), clustered with union-find. The canonical
  name is the most frequent spelling; the cluster confidence is its
  weakest link, and shaky clusters are flagged for human review instead
  of being silently trusted. `link_to_registry` matches a resolved
  entity to a known-entity registry on normalized name, or leaves it
  unlinked — it never guesses.
- **Document classification** (`docintel/classification.py`) — labels
  each document invoice / earnings release / regulatory filing /
  research note from title patterns plus extracted-field signals
  (revenue + EPS, single amount). A document with no signal clearing
  the threshold is returned as "unclassified" with its weak signals
  listed, never force-labeled.
- **Retrieval** (`docintel/retrieval.py`) — a TF-IDF index over the
  extracted machine-readable text, ranked by cosine similarity.
- **Evaluation** (`docintel/evaluation.py`) — per-field precision /
  recall / F1 against seeded ground truth, plus retrieval precision@k.
  Every miss is named (wrong / missing field), not hidden in a number.
- **Versioned registry** (`docintel/registry.py`) — pipeline versions
  with config, metrics and stage (staging → production → archived);
  explicit promotion and rollback, one production version at a time.
- **Orchestration** (`docintel/service.py`) — ingest → layout →
  extract → index for a whole batch, with a throughput report and a
  quarantine queue: documents below the confidence threshold (0.80)
  are flagged for review instead of being trusted or dropped silently.
- **Serving API** (`docintel/api.py`) — standard-library HTTP service:
  `GET /documents`, `GET /documents/<id>`, `GET /search?q=`,
  `GET /metrics`.
- **Discrepancy agent** (`docintel/discrepancy.py`, added Dec 8, 2026
  for Tower AI Data Engineer 8446984) — investigates conflicting
  extracted values for the same field across sources: weighs each
  candidate by source authority (tables are authoritative for money
  fields) and extraction confidence, auto-resolves only on a clear
  lead, and escalates close calls, low-confidence values and material
  money conflicts for human review. Every decision records full source
  traceability (document, source block, source type, confidence) and a
  reasoning trace in an append-only audit trail with a review queue.
- **Expert-decision evaluation** (`docintel/expert_eval.py`, added
  Dec 8, 2026) — a seeded evaluation dataset of discrepancy cases with
  known expert decisions; scores the agent on agreement rate, false
  auto-resolves and review-escalation recall, naming every miss.
  Current result: 6/6 agreement, 0 false auto-resolves, review recall
  1.0 (see `python run_discrepancy_demo.py`).

## Run it

```bash
python run_demo.py
python run_discrepancy_demo.py
```

Standard library only — no installs. Tests:

```bash
python -m pytest tests/ -q
```

## Layout

```
docintel/
  documents.py    seeded synthetic documents (pages of layout blocks)
  layout.py       layout segmentation / detection stage
  extraction.py   field + table extraction with confidences
  retrieval.py    TF-IDF index over extracted text
  evaluation.py   extraction F1 + retrieval precision@k
  registry.py     versioned pipeline registry, promote / rollback
  service.py      batch orchestration + quarantine queue
  api.py          stdlib HTTP serving API
  discrepancy.py  discrepancy investigation agent + audit trail
  expert_eval.py  expert-decision evaluation dataset + scoring
run_demo.py       end-to-end demo: generate -> process -> report
run_discrepancy_demo.py  discrepancy agent demo, scored vs experts
tests/            pytest suite
```

## Honest limits

The layout detector is a deterministic rule-based stand-in that reads
the same features a learned detector would (bounding box, font size,
bold, position, text shape) — it is not a trained ViT or DETR model,
and no PyTorch, Transformers or HuggingFace code runs here. The
documents are seeded synthetic pages, not real PDFs or scanned images,
so there is no OCR, no image preprocessing and no billion-page scale
in this demo; the pipeline measures pages/sec on the synthetic batch
instead. The project demonstrates the exact pipeline shape the role
asks for — layout detection, extraction with confidence, retrieval,
evaluation, versioning, quarantine and serving — with each stage's
interface ready for the real model to plug in. The resume does NOT
claim production computer-vision, NLP or PDF-processing experience;
those are listed as gaps in the application package.
