"""Prediction logging, signal governance and ML indexing (local model).

Models the ML Data Platform / ML Indexing surface in-process: governed
signals (owner, purpose, PII flag, retention), append-only prediction
logging with request-id deduplication, label joins that build training
rows, and a small inverted index for low-latency candidate retrieval.
All data is synthetic; no Spark, Iceberg, Kubernetes or live service runs.
"""
from __future__ import annotations

from collections import defaultdict


class SignalRegistry:
    """Governance gate: a signal must be registered before it is logged."""

    def __init__(self):
        self.signals: dict[str, dict] = {}

    def register(self, name: str, owner: str, purpose: str,
                 contains_pii: bool = False, retention_days: int = 90) -> dict:
        problems = []
        if not name or not owner or not purpose:
            problems.append("name, owner and purpose are required")
        if retention_days <= 0:
            problems.append("retention_days must be positive")
        if contains_pii and retention_days > 30:
            problems.append("PII signals must retain at most 30 days")
        if name in self.signals:
            problems.append(f"signal {name!r} already registered")
        if problems:
            return {"ok": False, "problems": problems}
        self.signals[name] = {"name": name, "owner": owner, "purpose": purpose,
                              "contains_pii": contains_pii,
                              "retention_days": retention_days}
        return {"ok": True, "problems": []}

    def allowed(self, name: str) -> bool:
        return name in self.signals


class PredictionLog:
    """Append-only prediction log; duplicate request ids are rejected."""

    def __init__(self, registry: SignalRegistry):
        self.registry = registry
        self.rows: list[dict] = []
        self._seen: set[str] = set()
        self.rejected = 0

    def log(self, request_id: str, model_version: str, score: float,
            signals: dict, ts: int) -> dict:
        problems = []
        if request_id in self._seen:
            problems.append("duplicate request_id")
        if not 0.0 <= score <= 1.0:
            problems.append("score outside [0, 1]")
        for name in signals:
            if not self.registry.allowed(name):
                problems.append(f"unregistered signal {name!r}")
        if problems:
            self.rejected += 1
            return {"ok": False, "problems": problems}
        self._seen.add(request_id)
        self.rows.append({"request_id": request_id,
                          "model_version": model_version, "score": score,
                          "signals": dict(signals), "ts": ts})
        return {"ok": True, "problems": []}

    def log_batch(self, batch: list[dict]) -> dict:
        accepted = sum(1 for r in batch if self.log(**r)["ok"])
        return {"accepted": accepted, "rejected": len(batch) - accepted}

    def training_rows(self, labels: dict[str, int]) -> list[dict]:
        """Join logged predictions with delayed labels for training data."""
        return [{**r, "label": labels[r["request_id"]]}
                for r in self.rows if r["request_id"] in labels]

    def summary(self) -> dict:
        by_version: dict[str, int] = defaultdict(int)
        for r in self.rows:
            by_version[r["model_version"]] += 1
        return {"logged": len(self.rows), "rejected": self.rejected,
                "by_version": dict(by_version)}


class InvertedIndex:
    """Token inverted index returning top-k candidates by token overlap."""

    def __init__(self):
        self.postings: dict[str, set[str]] = defaultdict(set)
        self.docs: dict[str, set[str]] = {}

    def add(self, doc_id: str, tokens: list[str]) -> None:
        if doc_id in self.docs:  # re-index replaces old postings
            for tok in self.docs[doc_id]:
                self.postings[tok].discard(doc_id)
        self.docs[doc_id] = set(tokens)
        for tok in self.docs[doc_id]:
            self.postings[tok].add(doc_id)

    def search(self, tokens: list[str], k: int = 10) -> list[tuple[str, int]]:
        scores: dict[str, int] = defaultdict(int)
        for tok in set(tokens):
            for doc_id in self.postings.get(tok, ()):  # only matching docs
                scores[doc_id] += 1
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked[:k]
