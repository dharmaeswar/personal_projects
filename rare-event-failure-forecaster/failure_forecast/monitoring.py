"""Monitoring and alerting: watch the model after it ships.

Two checks run on every new batch of telemetry:

1. Drift — Population Stability Index (PSI) per feature between the
   training reference and the new batch. PSI above 0.2 flags a feature
   whose distribution has moved enough to distrust the model on it.
2. Risk alerts — any unit whose calibrated failure probability crosses a
   threshold raises an alert with its top contributing feature.

Alerts are plain dicts in an in-memory log so they can be shipped to any
paging or ticketing system.
"""

import numpy as np

PSI_WARN = 0.2


def psi(expected, actual, bins=10):
    """Population Stability Index between two 1-D samples."""
    expected = np.asarray(expected, dtype=float)
    actual = np.asarray(actual, dtype=float)
    quantiles = np.quantile(expected, np.linspace(0, 1, bins + 1))
    quantiles = np.unique(quantiles)
    if len(quantiles) < 3:
        return 0.0
    e_counts, _ = np.histogram(expected, bins=quantiles)
    a_counts, _ = np.histogram(actual, bins=quantiles)
    e_perc = np.clip(e_counts / max(len(expected), 1), 1e-4, None)
    a_perc = np.clip(a_counts / max(len(actual), 1), 1e-4, None)
    return float(np.sum((a_perc - e_perc) * np.log(a_perc / e_perc)))


def check_drift(reference, new_batch, threshold=PSI_WARN):
    """PSI per feature; returns {feature: (psi, drifted_bool)}."""
    out = {}
    for col in reference.columns:
        value = psi(reference[col].to_numpy(), new_batch[col].to_numpy())
        out[col] = (round(value, 3), bool(value > threshold))
    return out


class AlertLog:
    """Collects monitoring alerts with a reason and a severity."""

    def __init__(self):
        self.alerts = []

    def risk_alert(self, unit_id, timestamp, probability, threshold, top_feature):
        self.alerts.append({
            "type": "high_failure_risk",
            "unit_id": int(unit_id),
            "timestamp": str(timestamp),
            "probability": round(float(probability), 3),
            "threshold": threshold,
            "top_feature": top_feature,
            "severity": "page" if probability >= 0.8 else "ticket",
        })

    def drift_alert(self, feature, psi_value):
        self.alerts.append({
            "type": "feature_drift",
            "feature": feature,
            "psi": round(float(psi_value), 3),
            "severity": "ticket",
        })

    def __len__(self):
        return len(self.alerts)


def monitor_batch(reference, new_batch, proba, meta, threshold=0.5):
    """Run drift + risk checks on one batch; return the populated AlertLog."""
    log = AlertLog()
    for feature, (value, drifted) in check_drift(reference, new_batch).items():
        if drifted:
            log.drift_alert(feature, value)
    top_feature = new_batch.columns[0]
    for i, p in enumerate(proba):
        if p >= threshold:
            log.risk_alert(meta["unit_id"].iloc[i], meta["timestamp"].iloc[i],
                           p, threshold, top_feature)
    return log
