# Trust Infra Secrets Operator

A Python model of the backend a Trust Infra team owns: a secrets
management service with envelope encryption, certificate issuance and
rotation, deny-by-default authorization, Helm-values rendering with
safety guardrails, and a Kubernetes-style reconciliation loop that
keeps desired state true -- plus a small HTTP API and metrics.

Built as a portfolio project for the **Affirm — Senior Software
Engineer, Backend (Trust Infra)** application (Greenhouse 8199161003,
Req JR104636): Python backend, AWS/MySQL/Kubernetes, secrets
management, authentication and authorization, cryptography,
certificate workloads, and Helm/operator patterns.

**All data is synthetic and local.** No real secrets, certificates,
Kubernetes cluster, AWS account or MySQL server is involved. The
cryptography is demonstration-grade (see below), the store is SQLite
standing in for MySQL, and the "cluster" is the reconciliation loop
over the local store. Nothing here describes a real Affirm system.

## What it does

- **Envelope encryption** (`trust_infra/crypto.py`) — each secret gets
  a fresh data key; the data key is wrapped by the master key and the
  ciphertext carries an HMAC-SHA256 integrity tag. Tampered envelopes
  and wrong master keys are rejected. Demonstration-grade only: the
  keystream is SHA-256 counter mode, not AES -- a real deployment
  would use a KMS/HSM and an audited AEAD cipher.
- **Store** (`trust_infra/store.py`) — SQLite tables for secrets,
  certificates, claims and audit, written in portable SQL with the
  same shape a MySQL deployment would use.
- **Authorization** (`trust_infra/authz.py`) — deny-by-default policy
  engine: a service identity may read a secret only when a rule
  grants that service, that action, and a matching resource pattern.
  Denials name the missing grant.
- **Certificates** (`trust_infra/certs.py`) — issue certificate
  records with a SHA-256 fingerprint and validity window, flag
  rotation when remaining lifetime drops below the threshold
  (default 7 days), revoke.
- **Helm rendering** (`trust_infra/helm.py`) — render a Deployment
  manifest from Helm-style values: resource requests/limits, a
  hardened securityContext (non-root, read-only root filesystem, all
  capabilities dropped) and secret volume mounts. Guardrails reject
  unsafe values: missing limits, requests over the platform caps
  (4 CPU, 8192 Mi), or limits below requests.
- **Operator** (`trust_infra/operator.py`) — reconciliation loop:
  create missing secrets, issue missing certificates, rotate
  certificates inside their rotation window, and revoke/delete state
  whose claim was removed. Every action is audited and counted.
- **Audit log** (`trust_infra/audit.py`) — append-only, hash-chained;
  editing or deleting an entry breaks the chain.
- **HTTP API** (`trust_infra/server.py`, stdlib only) — `/health`,
  `/metrics`, secret create/metadata/rotate, certificate issue/read,
  expiring-soon list, authz checks, reconcile, audit. Secret values
  are never returned by GET.

- **Rotation planner** (`trust_infra/rotation_planner.py`, Nike IAM
  secrets-management update, Dec 17, 2026) — credential inventory for
  API keys, database passwords, tokens and certificates: per-kind
  max-age rotation policy, overdue ordering, hardcoded/plaintext
  storage-risk flags, and unused access-grant detection for cleanup.

## Run it

```bash
python run_service.py --port 8080
curl localhost:8080/health
curl -X POST localhost:8080/v1/reconcile -d '{"claims": [
  {"name": "payments/db", "kind": "secret", "spec": {"value": "hunter2"}},
  {"name": "web-tls", "kind": "certificate", "spec": {"subject": "web.internal"}}
]}'
curl localhost:8080/metrics
```

Set `TRUST_INFRA_MASTER_KEY` (base64, 32 bytes) to keep one master key
across restarts; without it a fresh key is generated per process.

## Tests

```bash
python -m pytest -q
```

58 tests, standard library only at runtime (pytest for tests).
