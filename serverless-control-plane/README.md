# Serverless Control Plane

A portfolio project for the **Elastic — Senior Software Engineer,
Serverless – Platform Control Plane** role (Greenhouse 8274523, Req
R12552). It models the orchestration layer behind a fully managed
serverless offering: distributed services that create, configure,
scale, and manage the lifecycle of serverless projects across AWS,
Google Cloud, and Azure, on a stateless architecture that separates
compute from storage.

**Demo project. Synthetic data only. No real cloud account, Kubernetes
cluster, or Elastic Cloud service is called.** Nothing here is a claim
about a real production platform, and no real incident history is
described.

## Skills used

Only skills Dharma has verified: Python, Bash, Linux, SQL, PyTest,
Terraform (used in his roles and hackathons, confirmed Nov 18, 2026),
Kubernetes and EKS concepts, Jenkins, Git. Go and Elastic Cloud on
Kubernetes (ECK) are JD-core skills Dharma does **not** yet have at
production level — they are flagged as gaps in the application
package, not claimed here. This project is written in Python (his
verified language) to show the control-plane concepts: lifecycle,
reconciliation, autoscaling, and on-call triage.

## What it does

- **Lifecycle state machine** (`control_plane/lifecycle.py`) —
  DRAFT → PROVISIONING → ACTIVE → SCALING / SUSPENDED → DELETING →
  DELETED, with FAILED as a retryable state. Illegal transitions are
  rejected, so the reconciler can never drive a project into a state
  the platform cannot serve.
- **Reconciler** (`control_plane/reconciler.py`) — one pass per
  project: starts provisioning, finishes it, applies a pending scale,
  or finishes a deletion. Provider failures are retried up to 3
  times, then the project is marked FAILED for a human instead of
  looping forever. A failed scale keeps the project ACTIVE at its
  current size rather than taking it down.
- **Multi-cloud providers** (`control_plane/providers.py`) —
  simulated AWS, Google Cloud, and Azure adapters with an audit log
  and failure injection, so retry and failure handling are testable
  with no cloud account.
- **Autoscaler** (`control_plane/autoscaler.py`) — compute units from
  observed demand: demand divided by a target requests-per-second
  per unit, rounded up and clamped to min/max bounds.
- **On-call triage** (`control_plane/incidents.py`) — one consistent
  severity rule (SEV1 / SEV2 / SEV3) from error rate and failed
  reconciles, so the rotation triages the same way at 3am as at noon.

## Run it

```bash
python3 run_demo.py
python3 -m pytest tests/ -q
```

The demo provisions one project per cloud, applies a demand spike
(450 req/s → 5 compute units), reconciles the scale-up, deletes one
project, and triages a high-error-rate signal.

## Honest limits

- Single-machine simulation; no real Kubernetes operator, no ECK,
  no real cloud APIs, no persistence beyond the in-memory audit log.
- The autoscaler rule is deliberately simple (one target RPS per
  unit); a production control plane would also weigh latency,
  storage, cost, and per-tenant limits.
- No production on-call or incident-response history is claimed.
