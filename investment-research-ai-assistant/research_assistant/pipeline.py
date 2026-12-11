"""Ingestion, scorecard and reliability monitoring for research workflows.

Added Dec 11, 2026 for Balyasny Applied AI Engineer / Data Scientist
(REQ8844, Austin): the JD asks for automated ingestion of structured and
unstructured sources, dashboards/scorecards/monitoring, and rigorous
evaluation with attention to bias, overfitting and reproducibility.
Stdlib only, deterministic, synthetic inputs.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date

REQUIRED_FIELDS = ("doc_id", "company", "doc_type", "date", "text")


@dataclass
class IngestResult:
    accepted: list = field(default_factory=list)
    rejected: list = field(default_factory=list)  # (doc_id, reason)
    duplicates: list = field(default_factory=list)

    @property
    def acceptance_rate(self) -> float:
        total = len(self.accepted) + len(self.rejected) + len(self.duplicates)
        return len(self.accepted) / total if total else 0.0


def _fingerprint(record: dict) -> str:
    payload = json.dumps(
        {k: record.get(k, "") for k in REQUIRED_FIELDS},
        sort_keys=True, ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def ingest_records(records, *, min_text_words: int = 20) -> IngestResult:
    """Validate structured/unstructured source records before indexing.

    Rejects missing fields, unparseable dates and too-short text;
    de-duplicates on a content fingerprint so a re-sent source file
    cannot silently double-weight retrieval.
    """
    result = IngestResult()
    seen = set()
    for record in records:
        doc_id = str(record.get("doc_id") or "<missing>")
        missing = [f for f in REQUIRED_FIELDS if not str(record.get(f) or "").strip()]
        if missing:
            result.rejected.append((doc_id, f"missing fields: {','.join(missing)}"))
            continue
        try:
            date.fromisoformat(str(record["date"]))
        except ValueError:
            result.rejected.append((doc_id, "unparseable date"))
            continue
        if len(str(record["text"]).split()) < min_text_words:
            result.rejected.append((doc_id, "text below minimum length"))
            continue
        fp = _fingerprint(record)
        if fp in seen:
            result.duplicates.append(doc_id)
            continue
        seen.add(fp)
        result.accepted.append({**record, "fingerprint": fp})
    return result


def corpus_scorecard(accepted, *, as_of: str, stale_days: int = 180) -> dict:
    """Dashboard-ready scorecard: coverage, freshness, source mix."""
    as_of_date = date.fromisoformat(as_of)
    companies, types, stale = {}, {}, []
    for rec in accepted:
        companies[rec["company"]] = companies.get(rec["company"], 0) + 1
        types[rec["doc_type"]] = types.get(rec["doc_type"], 0) + 1
        age = (as_of_date - date.fromisoformat(str(rec["date"]))).days
        if age > stale_days:
            stale.append(rec["doc_id"])
    total = len(accepted)
    # Coverage bias check: one company dominating the corpus skews answers.
    max_share = max(companies.values()) / total if total else 0.0
    return {
        "documents": total,
        "companies": len(companies),
        "by_company": dict(sorted(companies.items())),
        "by_type": dict(sorted(types.items())),
        "stale_documents": sorted(stale),
        "max_company_share": round(max_share, 4),
        "coverage_bias_flag": max_share > 0.5,
    }


def reliability_monitor(runs, *, max_latency_ms: float = 2000.0,
                        min_groundedness: float = 0.9) -> dict:
    """Monitor deployed-app runs: alert on latency / groundedness breaks."""
    alerts = []
    for run in runs:
        if run.get("latency_ms", 0) > max_latency_ms:
            alerts.append((run.get("query_id", "?"), "latency breach"))
        if run.get("groundedness", 1.0) < min_groundedness:
            alerts.append((run.get("query_id", "?"), "groundedness below floor"))
        if run.get("guardrail_pass") is False:
            alerts.append((run.get("query_id", "?"), "guardrail failure"))
    n = len(runs)
    return {
        "runs": n,
        "alerts": alerts,
        "alert_rate": round(len(alerts) / n, 4) if n else 0.0,
        "mean_latency_ms": round(sum(r.get("latency_ms", 0) for r in runs) / n, 2) if n else 0.0,
        "healthy": not alerts,
    }


def reproducibility_check(run_fn, inputs) -> dict:
    """Run twice; identical outputs prove the pipeline is deterministic."""
    first = [run_fn(x) for x in inputs]
    second = [run_fn(x) for x in inputs]
    digest = hashlib.sha256(
        json.dumps(first, sort_keys=True, default=str).encode()).hexdigest()
    return {"reproducible": first == second, "runs": len(inputs),
            "output_digest": digest[:16]}


def holdout_gap(train_score: float, holdout_score: float,
                *, tolerance: float = 0.15) -> dict:
    """Overfitting guard: flag when holdout lags train beyond tolerance."""
    gap = round(train_score - holdout_score, 4)
    return {"train": train_score, "holdout": holdout_score, "gap": gap,
            "overfit_flag": gap > tolerance}
