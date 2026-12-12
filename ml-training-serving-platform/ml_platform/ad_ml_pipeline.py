"""End-to-end ad ML pipeline: ingestion -> features -> training -> serving -> monitoring.

Built for an ad-platform ML engineer role (FreeWheel-style premium video
advertising): the ML model is one part of a larger system, so this module
covers the whole path with logging, metrics, and robust error handling at
every stage.

Stages
------
1. Ingestion   -- validate raw impression events; bad rows are quarantined
                  with a reason instead of crashing the pipeline.
2. Features    -- compute per-impression features (hour bucket, device,
                  publisher quality, historical CTR with smoothing).
3. Training    -- logistic regression (plain-Python gradient descent) with
                  a held-out split; reports accuracy, AUC, log-loss and a
                  train-vs-validation gap as an overfitting check.
4. Serving     -- score impressions with per-request latency tracking;
                  profile p50/p95 latency and throughput.
5. Monitoring  -- population stability index (PSI) drift check between the
                  training baseline and live feature distributions, plus
                  error-rate alerting.

All data is synthetic and seeded. No real advertiser, publisher, or user
data is used anywhere.
"""

from __future__ import annotations

import logging
import math
import random
import time
from dataclasses import dataclass, field

logger = logging.getLogger("ad_ml_pipeline")

DEVICES = ("ctv", "mobile", "desktop", "tablet")
REQUIRED_FIELDS = ("impression_id", "publisher_id", "device", "hour", "clicked")


# ---------------------------------------------------------------- ingestion
@dataclass
class IngestResult:
    accepted: list[dict] = field(default_factory=list)
    quarantined: list[dict] = field(default_factory=list)  # {"row":..., "reason":...}

    @property
    def error_rate(self) -> float:
        total = len(self.accepted) + len(self.quarantined)
        return len(self.quarantined) / total if total else 0.0


def ingest(events: list[dict]) -> IngestResult:
    """Validate raw impression events; quarantine bad rows with reasons."""
    result = IngestResult()
    seen_ids: set = set()
    for row in events:
        reason = None
        if not isinstance(row, dict):
            reason = "not_a_record"
        elif any(f not in row or row[f] is None for f in REQUIRED_FIELDS):
            reason = "missing_required_field"
        elif row["device"] not in DEVICES:
            reason = "unknown_device"
        elif not isinstance(row["hour"], int) or not 0 <= row["hour"] <= 23:
            reason = "hour_out_of_range"
        elif row["clicked"] not in (0, 1):
            reason = "label_not_binary"
        elif row["impression_id"] in seen_ids:
            reason = "duplicate_impression_id"
        if reason:
            result.quarantined.append({"row": row, "reason": reason})
            logger.warning("quarantined impression: %s", reason)
        else:
            seen_ids.add(row["impression_id"])
            result.accepted.append(row)
    logger.info(
        "ingest complete: accepted=%d quarantined=%d error_rate=%.4f",
        len(result.accepted), len(result.quarantined), result.error_rate,
    )
    return result


def generate_events(n: int = 4000, seed: int = 42) -> list[dict]:
    """Seeded synthetic premium-video ad impressions with a learnable signal."""
    rng = random.Random(seed)
    events = []
    for i in range(n):
        device = rng.choice(DEVICES)
        hour = rng.randrange(24)
        publisher_quality = round(rng.betavariate(5, 2), 4)  # 0..1, skewed high
        hist_ctr = round(min(0.3, max(0.001, rng.gauss(0.05, 0.03))), 4)
        # True click model: prime-time CTV on quality publishers clicks more.
        logit = (
            -4.2
            + (1.8 if device == "ctv" else 0.0)
            + (1.4 if 18 <= hour <= 22 else 0.0)
            + 3.0 * publisher_quality
            + 10.0 * hist_ctr
        )
        p_click = 1.0 / (1.0 + math.exp(-logit))
        events.append({
            "impression_id": f"imp-{i:06d}",
            "publisher_id": f"pub-{rng.randrange(40):02d}",
            "device": device,
            "hour": hour,
            "publisher_quality": publisher_quality,
            "hist_ctr": hist_ctr,
            "clicked": 1 if rng.random() < p_click else 0,
        })
    return events


# ----------------------------------------------------------------- features
FEATURE_NAMES = (
    "is_ctv", "is_mobile", "prime_time", "hour_sin", "hour_cos",
    "publisher_quality", "hist_ctr_smoothed", "quality_x_ctr",
)


def compute_features(row: dict, global_ctr: float = 0.05, smoothing: float = 20.0) -> list[float]:
    """Feature computation for one impression (same code train and serve)."""
    hist = float(row.get("hist_ctr", global_ctr))
    # Bayesian smoothing toward the global CTR keeps sparse publishers sane.
    smoothed = (hist * 100.0 + global_ctr * smoothing) / (100.0 + smoothing)
    quality = float(row.get("publisher_quality", 0.5))
    angle = 2.0 * math.pi * int(row["hour"]) / 24.0
    return [
        1.0 if row["device"] == "ctv" else 0.0,
        1.0 if row["device"] == "mobile" else 0.0,
        1.0 if 18 <= int(row["hour"]) <= 22 else 0.0,
        math.sin(angle),
        math.cos(angle),
        quality,
        smoothed,
        quality * smoothed,
    ]


# ----------------------------------------------------------------- training
def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


@dataclass
class AdClickModel:
    weights: list[float]
    bias: float
    feature_names: tuple = FEATURE_NAMES

    def predict_proba(self, features: list[float]) -> float:
        return _sigmoid(self.bias + sum(w * x for w, x in zip(self.weights, features)))


def _auc(scores: list[float], labels: list[int]) -> float:
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return 0.5
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def _metrics(model: AdClickModel, X: list[list[float]], y: list[int]) -> dict:
    scores = [model.predict_proba(x) for x in X]
    eps = 1e-12
    logloss = -sum(
        yi * math.log(max(eps, s)) + (1 - yi) * math.log(max(eps, 1 - s))
        for s, yi in zip(scores, y)
    ) / len(y)
    accuracy = sum(1 for s, yi in zip(scores, y) if (s >= 0.5) == bool(yi)) / len(y)
    return {"accuracy": accuracy, "auc": _auc(scores, y), "log_loss": logloss}


def train(rows: list[dict], epochs: int = 300, lr: float = 0.5,
          l2: float = 1e-3, val_fraction: float = 0.25, seed: int = 7) -> tuple[AdClickModel, dict]:
    """Train logistic regression; return model + train/val metrics.

    The train-vs-validation AUC gap is reported as an overfitting check.
    """
    if len(rows) < 50:
        raise ValueError("need at least 50 rows to train")
    rng = random.Random(seed)
    shuffled = rows[:]
    rng.shuffle(shuffled)
    split = int(len(shuffled) * (1 - val_fraction))
    train_rows, val_rows = shuffled[:split], shuffled[split:]
    global_ctr = sum(r["clicked"] for r in train_rows) / len(train_rows)
    X_tr = [compute_features(r, global_ctr) for r in train_rows]
    y_tr = [r["clicked"] for r in train_rows]
    X_va = [compute_features(r, global_ctr) for r in val_rows]
    y_va = [r["clicked"] for r in val_rows]

    d = len(FEATURE_NAMES)
    w = [0.0] * d
    b = 0.0
    n = len(X_tr)
    for _ in range(epochs):
        grad_w = [0.0] * d
        grad_b = 0.0
        for x, yi in zip(X_tr, y_tr):
            err = _sigmoid(b + sum(wi * xi for wi, xi in zip(w, x))) - yi
            for j in range(d):
                grad_w[j] += err * x[j]
            grad_b += err
        for j in range(d):
            w[j] -= lr * (grad_w[j] / n + l2 * w[j])
        b -= lr * grad_b / n

    model = AdClickModel(weights=w, bias=b)
    report = {
        "train": _metrics(model, X_tr, y_tr),
        "validation": _metrics(model, X_va, y_va),
        "global_ctr": global_ctr,
        "n_train": len(train_rows),
        "n_validation": len(val_rows),
    }
    report["auc_gap"] = report["train"]["auc"] - report["validation"]["auc"]
    logger.info("trained: val_auc=%.4f auc_gap=%.4f",
                report["validation"]["auc"], report["auc_gap"])
    return model, report


# ------------------------------------------------------------------ serving
@dataclass
class ServingStats:
    requests: int = 0
    errors: int = 0
    latencies_ms: list[float] = field(default_factory=list)

    def percentile(self, q: float) -> float:
        if not self.latencies_ms:
            return 0.0
        ordered = sorted(self.latencies_ms)
        idx = min(len(ordered) - 1, int(q * len(ordered)))
        return ordered[idx]

    def profile(self, wall_seconds: float) -> dict:
        return {
            "requests": self.requests,
            "errors": self.errors,
            "error_rate": self.errors / self.requests if self.requests else 0.0,
            "p50_latency_ms": self.percentile(0.50),
            "p95_latency_ms": self.percentile(0.95),
            "throughput_rps": self.requests / wall_seconds if wall_seconds > 0 else 0.0,
        }


class AdServingService:
    """Production-style serving wrapper: validation, metrics, error handling."""

    def __init__(self, model: AdClickModel, global_ctr: float = 0.05):
        self.model = model
        self.global_ctr = global_ctr
        self.stats = ServingStats()

    def score(self, row: dict) -> dict:
        """Score one impression. Bad input returns an error payload, never raises."""
        start = time.perf_counter()
        self.stats.requests += 1
        try:
            check = ingest([row])
            if check.quarantined:
                raise ValueError(check.quarantined[0]["reason"])
            features = compute_features(row, self.global_ctr)
            p_click = self.model.predict_proba(features)
            return {"impression_id": row["impression_id"], "p_click": p_click, "error": None}
        except Exception as exc:  # serving must degrade, not crash
            self.stats.errors += 1
            logger.warning("serving error: %s", exc)
            return {"impression_id": row.get("impression_id"), "p_click": None, "error": str(exc)}
        finally:
            self.stats.latencies_ms.append((time.perf_counter() - start) * 1000.0)

    def score_batch(self, rows: list[dict]) -> tuple[list[dict], dict]:
        start = time.perf_counter()
        results = [self.score(r) for r in rows]
        return results, self.stats.profile(time.perf_counter() - start)


# --------------------------------------------------------------- monitoring
def psi(baseline: list[float], live: list[float], bins: int = 10) -> float:
    """Population stability index between baseline and live distributions."""
    if not baseline or not live:
        return 0.0
    lo, hi = min(baseline), max(baseline)
    if hi == lo:
        return 0.0
    width = (hi - lo) / bins

    def shares(values: list[float]) -> list[float]:
        counts = [0] * bins
        for v in values:
            idx = min(bins - 1, max(0, int((v - lo) / width)))
            counts[idx] += 1
        return [max(c / len(values), 1e-4) for c in counts]

    base_shares, live_shares = shares(baseline), shares(live)
    return sum((l - b) * math.log(l / b) for b, l in zip(base_shares, live_shares))


def monitor(baseline_rows: list[dict], live_rows: list[dict],
            psi_threshold: float = 0.2) -> dict:
    """Drift + data-quality monitoring report with alert flags."""
    base_q = [float(r.get("publisher_quality", 0.5)) for r in baseline_rows]
    live_q = [float(r.get("publisher_quality", 0.5)) for r in live_rows]
    base_ctr = [float(r.get("hist_ctr", 0.05)) for r in baseline_rows]
    live_ctr = [float(r.get("hist_ctr", 0.05)) for r in live_rows]
    report = {
        "psi_publisher_quality": psi(base_q, live_q),
        "psi_hist_ctr": psi(base_ctr, live_ctr),
        "baseline_click_rate": (
            sum(r["clicked"] for r in baseline_rows) / len(baseline_rows)
            if baseline_rows else 0.0
        ),
        "live_click_rate": (
            sum(r["clicked"] for r in live_rows) / len(live_rows) if live_rows else 0.0
        ),
    }
    report["drift_alert"] = (
        report["psi_publisher_quality"] > psi_threshold
        or report["psi_hist_ctr"] > psi_threshold
    )
    if report["drift_alert"]:
        logger.warning("drift alert: %s", report)
    return report


def run_pipeline(n: int = 4000, seed: int = 42) -> dict:
    """Full end-to-end run: ingest -> train -> serve -> monitor."""
    events = generate_events(n=n, seed=seed)
    ingested = ingest(events)
    model, train_report = train(ingested.accepted)
    service = AdServingService(model, global_ctr=train_report["global_ctr"])
    _, serving_profile = service.score_batch(ingested.accepted[:500])
    drift = monitor(ingested.accepted, ingested.accepted[:500])
    return {
        "ingest": {"accepted": len(ingested.accepted),
                   "quarantined": len(ingested.quarantined),
                   "error_rate": ingested.error_rate},
        "training": train_report,
        "serving": serving_profile,
        "monitoring": drift,
    }
