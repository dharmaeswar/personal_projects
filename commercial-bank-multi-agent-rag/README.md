# Commercial Bank Multi-Agent RAG

A multi-agent retrieval-augmented generation system that answers
commercial-banking questions over numeric financial statements and textual
credit memos — the kind of Applied AI system the Capital One Commercial
Bank Data Science team builds: multi-agent orchestration, advanced RAG
over numeric and textual data, context engineering, evaluation and
validation, and deployment-ready reporting.

All borrowers, figures and memos are synthetic and invented. No real bank,
borrower or account data is used. No real LLM or API calls: the agents are
deterministic rule-based policies with seeded data, so every run is
reproducible offline. A real LLM (LangChain) agent plugs into the same
`plan / retrieve / answer / validate` interfaces.

## The problem

A commercial-banking question mixes two kinds of evidence. "Is BlueRock in
compliance with its leverage covenant?" needs exact figures (debt, EBITDA,
interest) to compute ratios AND the covenant text for the limits. A plain
text search ranks the memo above the figures table and drops the operands;
a plain table lookup cannot answer "what does the memo say about
supply-chain risk?". This pipeline runs four agents so each question gets
the right evidence, the answer is computed from that evidence only, and a
validator re-checks every number before the answer ships.

## The four agents

- **Planner** (`agents.py`): splits a question into subtasks — numeric
  lookup, text lookup, ratio computation, covenant check.
- **Retriever** (`agents.py`, `retrieval.py`): hybrid retrieval — an exact
  numeric-table lookup (ratio questions also pull the operands the ratio
  needs; comparison questions pull the metric for every borrower) plus
  TF-IDF text search, then context engineering (`context.py`): numeric
  facts first, duplicate sentences dropped, packed into a character
  budget with citations kept.
- **Analyst** (`agents.py`): composes the answer from the packed context
  only. Ratios are computed from figures parsed out of the context, with
  the formula shown; covenant verdicts are computed from the same
  figures. If a needed figure is missing, it says so instead of guessing.
- **Validator** (`agents.py`): re-checks every number in the answer — it
  must appear verbatim in the context or be recomputable from the context
  figures. The analyst's own computed values are never trusted; they are
  recomputed here. Covenant verdicts are recomputed the same way.

## Run it

```bash
pip install -r requirements.txt
python run_pipeline.py "Is BlueRock Packaging Co in compliance with its leverage covenant?"
python run_evaluation.py     # 8 seeded cases; exit 0 when all pass and grounded
python -m pytest -q          # 26 tests
```

`run_pipeline.py` writes `pipeline_report.txt`; `run_evaluation.py`
writes `evaluation_report.txt`.

## Results (seeded, reproducible)

| Metric | Result |
| --- | --- |
| Answer accuracy (8 seeded cases) | 100% |
| Groundedness (validator PASS) | 100% |
| Citation coverage | 100% |
| Tests | 26/26 pass |

Example — covenant check:

```
Q: Is BlueRock Packaging Co in compliance with its leverage covenant?
Plan: numeric-lookup, text-lookup, compute-ratio, covenant-check
A: BlueRock Packaging Co is in breach: leverage 4.00x against a maximum
   of 3.5x, interest coverage 2.00x against a minimum of 2.0x.
Validation: PASS
```

The harness caught real design faults while it was built: an early version
let the analyst compute ratios from the figures table behind the corpus
instead of from retrieved context, so the validator (correctly) flagged
the operands as ungrounded; and the retriever's text cap cut numeric
facts, so comparison questions saw only one borrower. Both are fixed:
the analyst parses figures only from context, and the cap applies to
text hits, not numeric facts.

## Conversational assistant layer (added Nov 29, 2026)

`bank_rag/assistant.py` puts the pipeline behind a multi-turn virtual
assistant — the shape of an Erica / Chat / Voice front end: a `ChatSession`
on a `chat` or `voice` channel routes each turn (greeting, question,
follow-up, escalation, or a request it must refuse), resolves follow-ups
against earlier turns ("And its interest coverage?" inherits BlueRock from
the previous turn), and still runs every banking question through the same
plan → retrieve → analyse → validate pipeline, so a spoken answer carries
the same citations and groundedness check as a chat answer.

- **Voice channel:** the answer is a short spoken summary — the first
  sentence of the pipeline answer, capped at 200 characters — because a
  voice channel cannot read out a long cited paragraph. Chat and voice
  agree on the facts (tested: same 3.50x leverage for Northgate on both).
- **Guardrails:** account-specific requests ("my balance", "transfer
  money") are refused — the assistant has no authenticated account context
  and never invents account figures. Escalation ("talk to a human") hands
  off with the transcript so far instead of guessing.
- **No invented figures:** a question the corpus cannot answer (e.g. cash
  flow from operations) gets no number at all — the pipeline falls back to
  the closest memo sentence, and the validator still checks every number.

Run it: `python run_assistant.py [chat|voice]` — a scripted 6-turn
conversation (greeting, leverage, follow-up coverage, covenant check,
refused balance request, escalation). Writes `assistant_report.txt`:
6 turns, 3 questions, grounded 3/3, 1 escalation, 1 guardrail refusal.

## HCM ontology grounding layer (added Dec 1, 2026)

`bank_rag/hcm_ontology.py` adds the domain-knowledge layer an HCM agent
needs — the shape of SAP SuccessFactors agent work: agents reason over
org structures, job taxonomies, proficiency frameworks and workforce
data, so their answers must be grounded in that ontology, not just in
retrieved text. A small synthetic HCM ontology (5 employees, 5 roles,
policies; all invented) provides:

- **Retrieval injection:** `ontology_facts_for_question()` injects the
  relevant ontology facts — manager chain, role skill requirements,
  policy text — as extra context for the analyst agent.
- **Grounding gate:** `validate_hcm_grounding()` checks every named HR
  entity in an answer against the ontology and verifies manager and
  approver claims against the reporting graph. A wrong manager ("Diego
  Alvarez reports to Priya Nair" — his manager is Sofia Rossi) fails
  the gate with a finding instead of shipping.
- **Approver and skill-gap logic:** leave over 10 days needs manager +
  HR approval; performance reviews are approved by the manager's
  manager; `role_skill_gap()` lists role-required skills an employee
  does not hold.

Run it: `python run_hcm_ontology.py` — 3 seeded HR questions (manager
chain, leave approval, role skills), all PASS, plus a negative case the
gate catches. Writes `hcm_ontology_report.txt`.

## Merchant-payments RAG extension (added Dec 4, 2026)

Same plan → retrieve → analyse → validate shape, pointed at a payments
operations team instead of a lending desk — the domain of the Worldpay /
Global Payments Senior Associate AI Engineer role. A conversational AI
assistant answers merchant questions about authorization rates,
chargeback rates and processing cost from retrieved evidence only, then
checks every answer against network operating thresholds (maximum
chargeback rate 1.00%, minimum authorization rate 95.00%).

- **Synthetic merchants** (`bank_rag/payments.py`): three merchants with
  seeded figures — Harbor Lane Outfitters (retail), Cascade Bistro
  Group (restaurants), Northpeak Travel Co (travel) — each with a
  statement document (transactions, approvals, chargebacks, gross
  volume, interchange fees), an operations memo (settlement lag, fraud
  patterns, decline causes) and a thresholds document.
- **Payments agents:** `PaymentsPlanner` (numeric lookup, text lookup,
  ratio computation, threshold check), `PaymentsAnalyst` (computes
  authorization rate, chargeback rate and effective processing cost
  from the packed context only; threshold verdicts are
  within/outside limits), `PaymentsValidator` (recomputes every rate
  from the context figures and re-checks the verdict — the analyst's
  own numbers are never trusted).
- **Comparison questions** pull every merchant's statement document so
  the analyst compares from evidence, e.g. "Which merchant has the
  highest authorization rate?" → Northpeak Travel Co at 97.15%.
- **Seeded results:** Cascade Bistro Group is outside limits
  (authorization 94.50% < 95.00% floor, chargeback 1.20% > 1.00% cap);
  Harbor Lane Outfitters is within limits (96.50% / 0.65%).

Run it: `python run_payments_demo.py` — default question checks
Cascade Bistro Group against its limits; any question can be passed
as an argument. Writes `payments_report.txt`.

## Layout

- `bank_rag/corpus.py` — synthetic borrowers, figures, memos, covenants
- `bank_rag/retrieval.py` — TF-IDF text index, numeric lookup, hybrid retrieval
- `bank_rag/context.py` — context engineering: budget, dedup, citations
- `bank_rag/agents.py` — Planner, Retriever, Analyst, Validator
- `bank_rag/assistant.py` — multi-turn ChatSession (chat/voice), routing, follow-ups, guardrails
- `bank_rag/pipeline.py` — plan → retrieve → analyse → validate
- `bank_rag/evaluate.py` — seeded eval set and metrics
- `bank_rag/hcm_ontology.py` — synthetic HCM ontology, retrieval injection, grounding gate
- `bank_rag/payments.py` — merchant-payments corpus, planner, analyst, validator, pipeline
- `run_pipeline.py`, `run_evaluation.py`, `run_assistant.py`, `run_hcm_ontology.py`, `run_payments_demo.py` — CLI entry points
- `tests/` — 66 pytest tests (14 for the assistant layer, 14 for the HCM ontology layer, 12 for the payments extension)

## Notes and limits

- The ranker is a TF-IDF baseline, not a neural embedding model, and
  there is no vector database — it measures the pipeline, not embedding
  quality. A real embedding model and vector store can replace
  `TextIndex.score` without changing the pipeline.
- No cloud services (no AWS/Spark/PyTorch/LangChain in the demo); the
  interfaces are shaped so those swap in without changing the agents.
- No fine-tuning in the demo: the pipeline covers context engineering,
  evaluation, validation and deployment reporting; a fine-tuned generator
  would replace the Analyst's rule-based composition.

## Enterprise AI governance layer (added Dec 11, 2026)

Updated for **SEI — Data Scientist II / Software Engineer II, Enterprise AI
(R0037210-1)**: the posting builds enterprise LLM/RAG/agent solutions with
governance, security, observability, testing and monitoring across the
lifecycle. `bank_rag/governance.py` wraps the pipeline in those controls:

- **Prompt registry:** versioned prompt templates; only an approved version
  renders, approving a new version retires the previous one — a prompt
  change is a reviewed release, not a silent edit.
- **Input guardrails:** prompt-injection phrases are blocked before
  retrieval; PII (email, SSN-shaped, card-shaped) is redacted, not blocked.
- **Output guardrails:** an answer ships only with citations and no PII;
  an uncited answer is held, never shown.
- **Observability:** every governed run records a trace (steps, latency,
  guardrail verdicts) aggregating to success and blocked rates.
- **Evaluation gate:** seeded cases must clear accuracy and groundedness
  thresholds before release.

Run it: `python run_governance_demo.py` — 3 questions (covenant check OK,
injection blocked, PII redacted), evaluation gate passed, writes
`governance_report.txt`. Suite: 76 tests pass.
