"""Serving layer: validate, score, meter — the production API surface.

``serve`` is the single entry point the HTTP server calls. It returns a
``(status, payload)`` pair in the style of the gateway projects: 200 with
the score, 422 with per-field errors, 400 for a malformed body or an
unknown model version. No request ever raises out of this function.
"""

import time

from . import model
from .metrics import ModelMetrics
from .registry import ModelRegistry
from .schema import ValidationError, validate_request


class PrepaymentServingApi:
    """Versioned prepayment scoring with metrics on every request."""

    def __init__(self, registry=None, metrics=None):
        self.registry = registry or ModelRegistry()
        self.metrics = metrics or ModelMetrics()

    def health(self):
        """Health payload: service up plus the registered model versions."""
        return {"status": "UP", "models": self.registry.versions(),
                "champion": self.registry.champion_version}

    def serve(self, payload):
        """Score one loan. Returns (status, payload dict)."""
        started = time.monotonic()
        try:
            cleaned = validate_request(payload)
        except ValidationError as exc:
            self.metrics.record(self.registry.champion_version, 0.0, error=True)
            return 422, {"error": "validation failed", "details": exc.errors}
        version = payload.get("model_version") if isinstance(payload, dict) else None
        try:
            resolved, cpr = self.registry.score(version, cleaned)
        except KeyError:
            self.metrics.record(self.registry.champion_version, 0.0, error=True)
            return 400, {"error": "unknown model version: %s" % version}
        smm = model.cpr_to_smm(cpr)
        latency_ms = (time.monotonic() - started) * 1000.0
        self.metrics.record(resolved, latency_ms)
        return 200, {
            "loan_id": cleaned["loan_id"],
            "model_version": resolved,
            "cpr": round(cpr, 6),
            "smm": round(smm, 6),
            "monthly_prepayment": round(
                model.monthly_prepayment(cleaned["balance"], smm), 2),
            "latency_ms": round(latency_ms, 3),
        }

    def metrics_summary(self):
        """Per-model request/error/latency summary for the /metrics route."""
        return {"models": self.metrics.summary_all()}
