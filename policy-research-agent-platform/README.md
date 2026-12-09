# Policy Research Agent Platform

An end-to-end platform for the kind of work in Perplexity's AI Policy &
Strategic Initiatives role: harness an agent to research high-stakes
policy and regulatory issues, harvest and prioritize inventions for
patenting, scan outputs for privacy and compliance problems, and assemble
a regulatory filing brief from the results.

Built for the **Perplexity — Member of Technical Staff (Software Engineer,
AI Policy and Strategic Initiatives)** role (Ashby
db7270c8-3eeb-45aa-b759-b65b9638c4a0, posted Dec 6, 2026): the JD's day-to-day
is agent-driven policy research, automated invention harvesting and
patenting with IP attorneys, privacy and compliance systems for frontier
products (Comet, Computer), regulatory filings, and first-party software
for recruiting and labor compliance.

**All data is synthetic and local.** The 12-document policy corpus, the
six invention disclosures, and the research questions are invented for
this project. No real bill, regulation, filing, or litigation text is
reproduced, no real model is called, and nothing here is legal advice.

## What it does

- **Policy corpus** (`policy_research/corpus.py`) — 12 synthetic documents
  (bills, regulations, guidance, filings, litigation) across US Federal,
  California, and EU jurisdictions, each with the obligations it imposes.
  Token-overlap search ranks documents for a question.
- **Research agent** (`policy_research/research.py`) — runs a research task
  as steps (retrieve → extract obligations → assess impact by jurisdiction
  → draft brief). A step that stalls (no matching source, ambiguous scope)
  is retried once with a broadened query; a second stall fails the task
  with the stall recorded. Seeded and deterministic.
- **Invention harvester** (`policy_research/inventions.py`) — scores each
  disclosure on novelty signals, claim count, product fit (Comet,
  Computer, Search), and prior-art overlap with a transparent weighted
  sum, and ranks patent candidates above a 0.65 threshold.
- **Compliance scan** (`policy_research/compliance.py`) — pattern checks
  for PII (email, phone, SSN) and confidentiality markers
  (attorney-client, work product, litigation hold) over the brief and
  every disclosure note. A critical finding fails the compliance gate.
- **Filing brief** (`policy_research/brief.py`) — assembles the citations,
  obligations, jurisdictions, top patent candidates, and compliance
  verdict into a regulatory filing brief, rendered as text and JSON.

## Run it

```bash
python3 run_research.py          # runs + writes the report; exit 1 on compliance FAIL
python3 -m pytest tests/ -q      # 26 tests
```

## Results (seed 0, `python3 run_research.py`)

- Research tasks: **3/3 complete** — incident reporting (3 citations,
  8 obligations), automated profiling (3 citations, 9 obligations),
  agent identity disclosure (3 citations, 7 obligations).
- Inventions ranked: **6, 4 patent candidates** — INV-005 verbatim-
  reproduction filter (0.978), INV-001 citation-grounded synthesis
  (0.970), INV-003 profiling opt-out sync (0.830), INV-006 minor-safe
  chatbot guardrails (0.812). INV-002 (0.633) and INV-004 (0.460) fall
  below the 0.65 threshold.
- Compliance: **FAIL, 1 critical finding** — a personal email planted in
  the INV-006 disclosure note (`j.park@example.com`) is caught by the PII
  scan. The run exits 1 so it can sit in a CI step. That is the scan
  working as designed, not a bug.

Full numbers in `policy_research_report.json` / `policy_research_report.txt`.

## Honesty limits

- The corpus, disclosures, and "agent" are simulated with seeded,
  deterministic rules — the platform demonstrates the workflow (research,
  harvest, scan, brief) and its measurement loop, not real policy
  research or real patent analysis.
- The invention score is a fixed weighted sum over hand-written signals,
  not a legal novelty assessment; the threshold is a project choice.
- The compliance scan is fixed regex patterns, not a production PII or
  privilege detector; it shows the gate shape, not production detection.
- No real LLM API is called; no external services or credentials are used.
