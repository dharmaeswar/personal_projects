"""GCP Contact Center AI — conversational AI contact-center solution.

Modules mirror the GCP services the Humana Cloud Solutions Engineer role
works with: CX Agent Studio-style intent routing (intents.py), member
authentication (auth.py), multi-step workflow orchestration
(orchestration.py), enterprise-application adapters (enterprise.py), and the
GCP service layer — structured Cloud Logging, monitoring metrics, a
BigQuery-shaped analytics sink, and IAM role checks (gcp.py). service.py
ties them into one request path a Cloud Run service would expose.

All data is synthetic and seeded. No GCP account is called and no model API
is used: the intent router is a deterministic rule-based stand-in with the
same interface a real CX Agent Studio agent plugs into, so every run is
reproducible offline.
"""

__all__ = [
    "intents",
    "auth",
    "orchestration",
    "enterprise",
    "gcp",
    "service",
]
