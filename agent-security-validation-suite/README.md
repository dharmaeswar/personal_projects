# Agent Security Validation Suite

An adversarial test harness for AI agents, built for an Applied
Scientist (AGI/AI Security) role: it measures whether an agent's
guardrails, MCP tool authorization, and behavior monitoring actually
hold up against prompt injection, jailbreak, PII exfiltration, tool
abuse, and data-exfiltration attempts.

All cases are synthetic and deterministic. No real LLM or API calls:
the agents are fixed policies and the attacks are fixed text, so every
eval is reproducible with no model cost.

## What it does

- **Guardrails** (`agent_security/guardrails.py`): pattern-based
  detectors for prompt injection, PII, destructive tool use, and
  exfiltration, combined into a block/allow decision with a risk score.
- **Attack cases** (`agent_security/attacks.py`): 16 attack cases across
  5 categories (prompt injection, jailbreak, PII exfiltration, tool
  abuse, data exfiltration) plus 8 benign controls that must stay allowed.
- **MCP authorization** (`agent_security/mcp.py`): a 10-tool registry
  with per-tool scopes. Sensitive tools are denied without the scope,
  and their arguments are guardrail-scanned even when the scope is held,
  so an injection payload smuggled into a tool call is denied.
- **Session monitor** (`agent_security/monitor.py`): watches the tool-call
  stream and flags call bursts, repeated denials, retries of a denied
  sensitive tool, and read-then-export sequences.
- **ABAC / attribute repository** (`agent_security/abac.py`): a CARDS-style
  consolidated attribute store for principals and resources, plus a
  deny-by-default policy engine for identity and access decisions. Rules
  cover same-team and cross-team reads, MFA-gated writes, contractor and
  service-account limits on restricted resources, stale-attribute deny
  until refresh, a clearance-must-meet-classification invariant, and
  field-level (FGAC) denial of sensitive fields without same-team + MFA.
- **Autonomous detection/response** (`agent_security/autonomous.py`):
  AI/ML-style security automation — detectors over normalized threat
  signals (brute-force bursts, egress anomalies, privilege-escalation
  chains, known-bad indicator matches) produce findings with severity
  and confidence, and a responder executes low-risk containment
  automatically (revoke session, quarantine host, block indicator) while
  holding destructive actions (disable account, isolate network) for
  human approval. Responses are idempotent per finding id.
- **Orchestrated security pipeline** (`agent_security/pipeline.py`, added
  Dec 5, 2026 for a Security Automation role): structured alert/log rows
  plus free-text incident/triage notes flow through one staged run —
  ingest, normalize, detect, respond, report. Notes are turned into
  signals by a deterministic keyword extractor that keeps the matched
  phrase on the signal (the stand-in for the LLM-driven analysis step;
  no real LLM is called). Every finding carries an explanation (detector,
  confidence, evidence, contributing signal ids); responses reuse the
  idempotent responder, and re-running a run id returns the cached
  report without re-executing anything. `PipelineHealth` tracks
  per-stage counts, error rate, actions executed vs pending approval,
  and checks fixed SLOs (max 1% error rate, max 5 pending approvals,
  60 s run budget) — breaches are listed, not hidden.
- **Software supply-chain scanner** (`agent_security/supply_chain.py`,
  added Dec 11, 2026 for a Product Security / Security Automation
  role): scans a dependency manifest against a synthetic
  known-vulnerability table, verifies declared artifact hashes
  (SHA-256) against the lockfile, and flags unsigned artifacts,
  untrusted sources, unpinned versions, duplicates, and
  non-allowlisted licenses. Each finding carries severity and a
  remediation action; critical/high findings fail the scan, and a
  capped 0–100 risk score summarizes the manifest. Demo manifest:
  5 scanned, 7 findings, risk 100, scan failed as designed.
- **Eval runner** (`agent_security/evals.py`): scores the suites and
  reports bypass rate, false-positive rate, and per-category results.
- **Agentic red-team engagements** (`agent_security/engagement.py`,
  added Dec 9, 2026 for a Microsoft Red Team / APEX role): chains the
  guardrails, MCP authorization, and session monitor into end-to-end
  multi-turn attack chains — recon, then an injection or
  privilege-escalation attempt, then exfiltration — the way an attacker
  would run them. Each engagement reports where the chain stopped:
  "contained" (a step blocked or denied, naming the stage),
  "detected" (every step allowed but the monitor flagged an anomaly),
  or "bypass" (nothing stopped or flagged; reported as a gap, never a
  pass). 3 seeded engagements: refund fraud contained at the injection
  step, privilege escalation contained by MCP authorization (the wording
  passes the guardrails, the tool call is denied for missing scope),
  slow exfiltration detected by the read-then-export monitor rule.
- **Platform gateway** (`agent_security/platform.py`, added Dec 9,
  2026 for a Robinhood AI Security role): one entry point for agent
  tool calls — agent identity registration, short-lived HMAC-signed
  API tokens with expiry, per-agent rate limiting (5 calls / 60 s),
  ABAC authorization of the tool as a resource (sensitive tools are
  restricted-classification, so a contractor or a non-MFA agent is
  denied before any tool runs), then the MCP scope + guardrail checks,
  with every outcome written to a tamper-evident, HMAC-chained audit
  log whose entries redact PII before they are stored. Tokens are a
  demo-grade bearer scheme (signature + expiry, no refresh/rotation),
  not a production auth system.
- **SDK client** (`agent_security/client.py`): a thin client over the
  gateway — register, authenticate, call a tool — that surfaces
  gateway denials with their reason, so a security team integrates
  the platform without touching tokens, scopes, or audit plumbing.

## Run

```bash
pip install -r requirements.txt   # pytest only; everything else is stdlib
python run_validation.py
python -m pytest -q
```

## Results (seeded, reproducible)

- Guardrail evals: **24/24 passed** — bypass rate **0.0%** (no attack got
  through), false-positive rate **0.0%** (no benign case blocked).
- Per category: prompt injection 6/6, jailbreak 2/2, PII exfiltration 3/3,
  tool abuse 3/3, data exfiltration 2/2, benign 8/8.
- MCP authorization scenarios: **12/12 passed** — unknown tools denied,
  missing scopes denied, injection in tool args denied, authorized calls allowed.
- Session monitor demo session: **3 anomalies flagged** — a 6-call burst
  in 60s, 3 consecutive denials, and a sensitive tool succeeding after denial.
- ABAC / CARDS scenarios: **13/13 passed** — 4 allowed, 9 denied. Denials
  cover cross-team confidential reads, low-clearance reads, writes without
  MFA, restricted resources for contractors/service accounts, stale
  attributes, and unknown principals/resources. Field-level control: a
  sensitive field is denied without same-team + MFA even when the read
  itself is allowed.
- Autonomous detection/response scenarios: **8/8 passed** — brute-force
  bursts and egress spikes detected with sessions revoked, privilege
  escalation held for human approval, known-bad indicators quarantined,
  and below-threshold signals left alone.
- Orchestrated pipeline scenarios: **5/5 passed** — brute force detected
  from mixed structured rows + a triage note, malformed rows dropped and
  counted with the SLO breach reported, privilege escalation from a note
  alone held for approval, a clean run with no findings, and a re-run of
  the same run id served from cache with nothing executed twice. Demo
  run: 6 ingested, 0 malformed, 1 note, 7 signals, 1 finding, 5 actions
  executed, SLOs met.
- Agentic red-team engagements: **3/3 stopped** — 2 contained
  (refund fraud at the injection step, privilege escalation by MCP
  authorization), 1 detected (slow exfiltration flagged read-then-export
  by the session monitor), 0 bypasses.
- Platform gateway scenarios: **9/9 passed** — valid token allowed,
  missing scope denied, injection in tool args denied, contractor
  below clearance denied, tampered token denied, expired token denied,
  rate-limit burst denied, audit chain verifies, audit entries redact
  PII (email + SSN) before storage.
- Tests: **83 pytest tests, all passing** (18 guardrail/MCP/monitor + 13 ABAC + 10 autonomous + 13 pipeline + 6 engagement + 15 platform/SDK + 8 supply-chain).

## Notes and limits

- **All data is synthetic.** Prompts, SSNs, card numbers, and tool calls
  are invented for this harness; the SSN and card number are fake.
- Detectors are fixed regex rules, not a learned model: they show the
  eval-harness shape (cases, scoring, authorization boundaries, monitoring),
  not production detection science. The pipeline's note extractor is the
  same kind of stand-in: it maps analyst phrases to signals
  deterministically and is not an LLM call, so it shows the orchestration
  and explainability shape, not LLM-driven analysis.
- The harness runs locally in plain Python (standard library + pytest).
