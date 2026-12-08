"""Production AI platform service.

A small, dependency-free service layer for a production AI application
of the kind described in the OptumRx AI Platform posting: a FastAPI-style
API surface (here served by the stdlib HTTP server in run_server.py) that
exposes LLM/RAG capabilities to operational systems, with streaming
responses, rate limiting, cost/latency tracking, PHI/PII guardrails,
a background job queue with retry, and observability hooks.

No real LLM is called. Retrieval runs over seeded synthetic pharmacy
documents and answers are assembled deterministically from retrieved
snippets, so every run is reproducible offline. A real LLM plugs into
the same ``retrieve -> generate -> validate`` interfaces.
"""

from .retrieval import RetrievalIndex, DOCUMENTS
from .guardrails import sanitize, detect_injection
from .streaming import TokenBucket, CostTracker, collect_stream
from .queue import JobQueue
from .observability import Metrics, log_event

__all__ = [
    "RetrievalIndex",
    "DOCUMENTS",
    "sanitize",
    "detect_injection",
    "TokenBucket",
    "CostTracker",
    "JobQueue",
    "Metrics",
    "log_event",
]
