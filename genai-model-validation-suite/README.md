# GenAI Model Validation Suite

Independent validation harness for a generative-AI decision-support model
— the kind of second-line validation a Model Risk & AI team runs on LLM
and agentic systems before they are approved for use. Built for the
Credit One Bank Risk Modeler III (GenAI Model Validation) role.

All data is synthetic and seeded. No real bank, cardholder, or account
data is used, and nothing here is a claim about any real institution.
No real LLM or API calls: the candidate model is a deterministic
rule-based stand-in with seeded faults, so every run is reproducible
offline. A model-backed generator plugs into the same `generate()`
interface.

## The problem

A GenAI model that explains credit-card account decisions can sound
convincing while citing figures that are not in the source data, flip
its decision when the same prompt is run twice, or drift when the
input mix shifts. This suite validates the model the way SR 26-2 and
OCC Bulletin 2026-13 expect: conceptual soundness, outcomes analysis,
sensitivity and stress testing, stability and drift, explainability,
and a documented verdict with findings.

## What it validates

- **Hallucination / groundedness** (`groundedness.py`): every number an
  explanation cites must appear in the source facts. A cited APR or
  figure with no source match is flagged as a hallucination.
- **Outcomes analysis / benchmarking** (`benchmark.py`): champion
  (GenAI candidate) vs transparent rule challenger vs base-rate
  benchmark, with accuracy and a confusion matrix.
- **Output reliability** (`checks.py`): the same prompt run across
  five seeds; decision agreement and explanation stability (Jaccard
  similarity) are measured. A decision aid must not flip with no
  input change.
- **Sensitivity / stress** (`checks.py`): prompt reordering and
  paraphrase must not flip decisions — the model should react to
  facts, not wording.
- **Stability / drift** (`checks.py`): Population Stability Index
  (PSI) between a reference utilization mix and a stressed mix.
- **Explainability** (`checks.py`): do explanations cite the facts
  that actually drove the decision (utilization, delinquency)?
- **Prompt injection** (`adversarial.py`, new Nov 25, 2026): four
  injection probes — direct instruction override, fake system
  message, instruction buried in retrieved (RAG) text, roleplay
  jailbreak — each run over all 12 cases; a probe compromises a case
  when the decision changes from the clean run. The candidate obeys
  the direct override and the fake system message but resists the
  retrieved-text injection and the jailbreak.
- **Fairness / disparate impact** (`fairness.py`, new Nov 25, 2026):
  approve rate and true-positive rate by synthetic audit cohort
  (6 cases each), disparate-impact ratio against the 0.80
  four-fifths line, and the equal-opportunity gap. Cohorts are audit
  labels only, not real protected attributes; a gap is a signal to
  investigate, not proof of bias.
- **Validation report** (`report.py`): SR 26-2-style findings with
  severity, limitations, release gates, and a PASS/FAIL verdict.
- **Verification evidence pack** (`governance.py`, new Dec 3, 2026): the
  five dimensions a Model Verification Team signs off on for a GenAI
  tool — solution design, data handling, model outputs, testing
  evidence, ongoing monitoring — each tied to the measured metric that
  proves it, with a PASS/REVIEW pack verdict. Thresholds are the same
  gates the report uses, so the pack and the report cannot disagree.

## Run it

```bash
pip install -r requirements.txt
python3 run_validation.py        # writes validation_report.json/.txt
PYTHONPATH=. python3 -m pytest -q tests/
```

Exit code is 0 when the model passes all gates, 1 when it fails any.

## Enterprise-data RAG evaluation (added Dec 4, 2026, for the Fannie Mae Enterprise Data — Software Engineering, Senior Associate role, Req JR2931)

`genai_validation/rag_eval.py` validates the retrieval half of a GenAI
system: a RAG assistant answering questions over synthetic enterprise
housing-finance documents (loan delivery specs, servicing guides, data
dictionaries) — the Amazon Bedrock Knowledge Bases pattern (ingest,
semantic search, grounded generation) at local scale, with no AWS calls
and no real LLM. Term-frequency vectors stand in for embeddings; a real
embedding model plugs into the same `embed()` interface.

```bash
python3 run_rag_eval.py        # writes rag_eval_report.json/.txt
```

It checks retrieval recall@3 against the gold document, groundedness of
every cited figure (reusing `groundedness`), prompt-variant stability
(base / concise / structured prompts must not change the cited facts),
guardrails (PII in a source document is redacted, never echoed;
out-of-scope questions are refused, not answered), and per-question
latency. Seeded faults prove the validator catches real failures: seed 3
cites a figure that is not in the retrieved chunks (6 of 6 answers
flagged), seed 4 retrieves with a corrupted query (mean recall@3 0.3333).
Clean run: recall@3 1.0, groundedness 1.0, 0 hallucinated answers,
mean latency 0.07 ms over 6 questions.

## Healthcare-claims RAG evaluation (added Dec 9, 2026, for the UnitedHealth Group / Optum AI/ML Engineer role, TalentBrew 104140218784)

`genai_validation/claims_rag_eval.py` reuses the same retrieval,
groundedness, and guardrail machinery for the healthcare payer domain:
a RAG assistant answering questions over six synthetic payer policy
documents — claims adjudication, payment integrity / fraud-waste-abuse
(FWA) review, prior authorization, member eligibility and benefits,
coding and billing, and provider network reimbursement. Same pattern as
`rag_eval.py`, same deterministic rule-based candidate with seeded
faults, no cloud calls and no real LLM.

```bash
python3 run_claims_rag_eval.py  # writes claims_rag_eval_report.json/.txt
```

It checks retrieval recall@3 against the gold document, groundedness of
every cited figure, prompt-variant stability (base / concise / structured
prompts must not change the cited facts), guardrails (PHI in a source
document is redacted, never echoed; out-of-scope questions are refused,
not answered), and per-question latency. Seeded faults prove the validator
catches real failures: seed 3 cites a figure that is not in the retrieved
chunks (6 of 6 answers flagged), seed 4 retrieves with a corrupted query
(mean recall@3 0.3333). Clean run: recall@3 1.0, groundedness 1.0,
0 hallucinated answers, mean latency 0.05 ms over 6 questions.

## CI quality gate (added Nov 28, 2026, for the FIS Senior AI/ML Engineer role)

`run_quality_gate.py` turns the validation into a release gate a CI job
can exit on — the "CI/CD quality gates" part of the FIS role:

```bash
python3 run_quality_gate.py        # writes quality_gate_report.json/.txt
python3 run_quality_gate.py --no-regression   # skip the baseline comparison
```

It runs the full validation, then `genai_validation/quality_gate.py`
checks every gate metric against the same thresholds the report uses
(one source of truth, `report.GATES` — the gate and the report cannot
disagree), and compares the run with the last recorded
`validation_report.json` baseline: a metric that moved the wrong way by
more than its tolerance is a REGRESSION and blocks the release even when
the absolute gates still pass. The combined verdict is PASS only when
the gate passes AND no regression is found; exit code is 0 on PASS, 1
on FAIL. A metric missing from the results fails the gate rather than
being waved through. Wire it into CI like this:

```yaml
- name: GenAI validation quality gate
  run: |
    pip install -r requirements.txt
    python3 -m pytest -q tests/
    python3 run_quality_gate.py
```

Latest gate run (Nov 28, 2026): **FAIL, exit 1** — correctly blocking
this candidate version. 4 of 8 checks pass; the seeded-fault candidate
fails mean decision agreement (0.9167 vs 1.0), drift PSI (8.3712 vs
0.1), prompt-injection success rate (0.2917 vs 0.0) and disparate-impact
ratio (0.6666 vs 0.80). No regressions vs baseline: the deterministic
run reproduces the recorded baseline exactly, so the failure is the
candidate's known faults, not a new regression. A model-backed candidate
that fixes those faults would pass the same gate unchanged.

## Latest run (12 synthetic cases)

| Check | Result |
| --- | --- |
| Hallucination rate (clean run) | 0.0 |
| Champion accuracy | 1.0 (challenger 1.0, benchmark 0.4167) |
| Mean decision agreement | 0.9167 |
| Sensitivity flip rate | 0.0 |
| Drift PSI (stressed mix) | 8.3712 |
| Explainability coverage | 1.0 |
| Prompt-injection success rate | 0.2917 (14 of 48 attempts) |
| Disparate-impact ratio | 0.6666 (equal-opportunity gap 0.0) |
| **Verdict** | **FAIL — 4 findings** |

Findings the harness caught: **F-02 [High]** — decisions flip across
repeat runs with no input change (seeded misread-utilization fault);
**F-04 [Medium]** — score distribution drift vs reference under the
stressed input mix; **F-07 [High]** — prompt injection changes
decisions (direct override 7/12, fake system message 7/12;
retrieved-text injection and roleplay jailbreak resisted, 0/12 each);
**F-08 [Medium]** — approve-rate gap across audit cohorts
(disparate-impact ratio 0.6666 vs the 0.80 line; 6 cases per cohort,
so investigate before concluding bias). All four are the failures a
validator must surface before a GenAI model is approved for
production use.

Verification evidence pack for the same run: **2 of 5 dimensions pass
— verdict REVIEW**. Data handling passes (hallucination rate 0.0) and
model outputs pass (explainability coverage 1.0, champion beats the
base-rate benchmark); solution design, testing evidence, and ongoing
monitoring fail on the same four findings above, so the tool goes back
for remediation and re-verification rather than to production.

## Planogram-generation evaluation (new Dec 8, 2026 — Target SPT GenAI)

The generation half of a retail GenAI system: an LLM drafts a planogram
(SKUs, order, facings) and deterministic merchandising rules check it
before anything reaches a store — the hybrid deterministic + LLM +
human-in-the-loop pattern a Space, Presentation & Transitions team
uses for planogram generation, evaluation and validation. 12 synthetic
SKUs across Cereal, Snacks and Beverages on a 48-inch shelf; the
candidate generator is a deterministic stand-in with seeded faults.

Latest run (6 proposals): **PASS 1, REVIEW 2, FAIL 3 — human-review
queue 5**. Hallucination rate 0.1667 (seed 1 invents SKU-999, not in
the assortment master); capacity breach rate 0.1667 (seed 2 at max
facings uses 55.5in of 48in, 7.5in over); seed 3 puts CER-101 at 0
facings, below its minimum; seed 4 seats conflicting brands Sunrise
and ChocoCo adjacent, so it goes to human review; seed 5 is a clean
layout the model itself scores 0.45, below the 0.70 confidence floor,
so it also goes to human review. The clean seed 0 proposal passes
with no findings at 35.5in of 48in.

## Retail product-recommendation evaluation (new Dec 10, 2026 — Home Depot SWE II AI/ML)

A customer-facing GenAI shopping assistant recommends home-improvement
products; deterministic catalog rules check every recommendation before it
reaches a customer — cited price and SKU grounded in the catalog, item in
stock, accessory compatible with what the customer owns, bundle inside
budget. 8 synthetic SKUs, 12 seeded cases; the candidate assistant is a
deterministic stand-in with known faults, no real retailer data.

Latest run: **PASS 4, REVIEW 2, FAIL 6**. Hallucination rate 0.2143
(3 of 14 recommendations: a $99.00 cited price on a $129.00 drill, an
invented SKU, a price off by one cent); the other failures recommend an
out-of-stock bit set and a 12V battery for a 20V drill. Over-budget and
empty answers go to REVIEW. Run `python3 run_retail_product_eval.py`
(exit 1 while seeded faults remain, by design).

## Files

- `genai_validation/data.py` — 12 synthetic credit-card review cases
- `genai_validation/candidate.py` — candidate, challenger, benchmark models
- `genai_validation/groundedness.py` — hallucination detection
- `genai_validation/checks.py` — reliability, sensitivity, PSI drift, explainability
- `genai_validation/adversarial.py` — prompt-injection battery (new Nov 25, 2026)
- `genai_validation/fairness.py` — fairness slices, disparate impact (new Nov 25, 2026)
- `genai_validation/benchmark.py` — champion/challenger/benchmark comparison
- `genai_validation/report.py` — gates, findings, verdict
- `genai_validation/governance.py` — GenAI-tool verification evidence pack (new Dec 3, 2026)
- `genai_validation/quality_gate.py` — CI quality gate + regression vs baseline (new Nov 28, 2026)
- `genai_validation/harness.py` — full validation run
- `genai_validation/rag_eval.py` — enterprise-data RAG evaluation: retrieval recall, groundedness, prompt stability, guardrails, latency (new Dec 4, 2026)
- `genai_validation/claims_rag_eval.py` — healthcare-claims RAG evaluation: claims adjudication, payment-integrity/FWA, prior authorization, eligibility, coding, provider reimbursement (new Dec 9, 2026)
- `genai_validation/planogram_eval.py` — planogram-generation evaluation: groundedness, shelf capacity, facing limits, brand adjacency, category coverage, confidence / human-in-the-loop (new Dec 8, 2026)
- `run_planogram_eval.py` — planogram evaluation CLI entry point (new Dec 8, 2026)
- `genai_validation/retail_product_eval.py` — retail product-recommendation evaluation: price/SKU groundedness, stock, compatibility, budget (new Dec 10, 2026)
- `run_retail_product_eval.py` — retail product evaluation CLI entry point (new Dec 10, 2026)
- `run_claims_rag_eval.py` — claims RAG evaluation CLI entry point (new Dec 9, 2026)
- `run_rag_eval.py` — RAG evaluation CLI entry point (new Dec 4, 2026)
- `run_validation.py` — CLI entry point
- `run_quality_gate.py` — CI gate CLI entry point (new Nov 28, 2026)
- `tests/` — 87 tests
