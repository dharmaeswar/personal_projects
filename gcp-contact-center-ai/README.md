# GCP Contact Center AI — Conversational AI on Google Cloud Platform

A conversational AI contact-center solution of the kind a Cloud Solutions
Engineer builds on GCP with Google CX Agent Studio: intent routing for
member conversations, member authentication, multi-step workflow
orchestration, integration with enterprise applications, and the GCP service
layer — Cloud Run, BigQuery analytics, IAM, Cloud Logging, and Cloud
Monitoring — around it.

Built as the role project for a **Humana — Cloud Solutions Engineer
(R-438166)** application: cloud-based customer-experience platforms,
conversational AI and contact-center solutions on GCP and Google CX Agent
Studio, with Cloud Run, BigQuery, IAM, APIs, logging, and monitoring.

**Demo project. Synthetic data only.** No real members, claims, or PHI; no
GCP account is called and no model API is used. The intent router is a
deterministic rule-based stand-in with the same interface a real CX Agent
Studio agent plugs into, and the enterprise adapters are deterministic
stand-ins a real API client replaces — so every run is reproducible offline.
It does not pretend a cloud run happened.

## What it does

- **Intent routing** (`contact_ai/intents.py`) — CX Agent Studio-style
  classification into claims status, billing, coverage, appointments, ID
  card, pharmacy, and greeting, with a confidence score and extracted
  parameters (claim number, member ID, date). Below the 0.55 confidence
  floor the router escalates instead of guessing.
- **Authentication** (`contact_ai/auth.py`) — member ID + date of birth +
  last four of the phone, constant-time comparison, 15-minute session
  tokens, lockout after 3 failed attempts. Protected intents refuse to run
  until the caller is authenticated.
- **Workflow orchestration** (`contact_ai/orchestration.py`) — multi-step
  flows as state machines: claim status (collect number → verify it belongs
  to the caller → report status, with an appeal handoff on denial), billing
  (premium due + deductible position), appointments (upcoming list).
- **Enterprise integrations** (`contact_ai/enterprise.py`) — adapters for
  member records, claims, billing, appointments, and coverage answers, with
  a strict own-member-only rule: a claim is only returned for its member.
- **GCP service layer** (`contact_ai/gcp.py`) — structured Cloud Logging
  entries, Cloud Monitoring counters and latency samples, a BigQuery-shaped
  analytics sink (`contact_center.conversation_events`) with intent counts
  and escalation rate, and IAM role checks (`member` / `agent` / `admin`).
- **Conversation service** (`contact_ai/service.py`) — one turn: route,
  enforce auth, run or continue the workflow, escalate low-confidence or
  agent requests with context, and record a log line, latency metric, and
  analytics row for every turn. Errors never leak a stack trace to the
  caller.

## Infrastructure

`iac/main.tf` declares the real GCP resources the service runs on — Cloud
Run service, BigQuery dataset and `conversation_events` table, IAM bindings
for the three roles, and a log sink — plus a GitHub Actions CI workflow
(`.github/workflows/ci.yml`) that runs the test suite on every push. The
Terraform is declared, not applied: no GCP project or credentials are used.

## Run it

```bash
python -m pytest tests/ -q        # 41 tests: unit, integration, regression
python run_demo.py                # authenticate, check a claim, check billing
```

Demo (seeded member Ada Lovelace, M-1002451, DOB 1962-04-17, phone …4821):

1. An unauthenticated claim question is refused until identity is verified.
2. After authentication, "What is the status of my claim?" asks for the
   claim number; "CLM-204207" reports the cardiology claim is in review.
3. "How much is my premium?" reports $42.00 due Dec 15 and the deductible
   position ($650.00 of $1,000.00 met).
4. "Is physical therapy covered?" answers from the coverage handbook.
5. A nonsense message falls back and escalates to a human agent.
6. The run ends with analytics: turns recorded, intent counts, escalation
   rate, mean turn latency, errors logged.

## Test coverage

41 pytest tests: intent routing (including fallback and contested
utterances), authentication (wrong factor, unknown member, 3-attempt lockout,
expiry, case-insensitive member ID), enterprise lookups (own-member rule,
unknown claim), the GCP layer (structured log JSON, latency means, BigQuery
intent counts and escalation rate, IAM denials), orchestration (happy path,
bad number recovery, wrong-member claim, denied-claim appeal), and the full
service (auth gate, end-to-end claim conversation, billing, coverage,
fallback escalation, handoff, metrics).
