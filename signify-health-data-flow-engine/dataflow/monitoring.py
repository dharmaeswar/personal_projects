"""Metrics, logging, and alerting.

Counts what the pipeline did, scans log lines for error spikes, and
raises an alert when a threshold is crossed — the monitoring loop
the JD describes ("analyze logs to identify and prevent potential
issues").
"""

from collections import Counter

ERROR_THRESHOLD = 5  # errors in one run trigger an alert
LAG_THRESHOLD = 50  # unprocessed records trigger an alert


class Metrics:
    def __init__(self):
        self.counters = Counter()
        self.alerts = []

    def inc(self, name, amount=1):
        self.counters[name] += amount

    def check_thresholds(self, lag):
        if self.counters["errors"] >= ERROR_THRESHOLD:
            self.alerts.append(
                f"ALERT: {self.counters['errors']} errors (threshold {ERROR_THRESHOLD})"
            )
        if lag >= LAG_THRESHOLD:
            self.alerts.append(f"ALERT: consumer lag {lag} (threshold {LAG_THRESHOLD})")
        return list(self.alerts)

    def snapshot(self):
        return dict(self.counters)


def scan_logs(log_lines):
    """Count log lines by level; return (counts, error_lines)."""
    counts = Counter()
    error_lines = []
    for line in log_lines:
        level = line.split(" ", 1)[0].upper() if line.strip() else "UNKNOWN"
        counts[level] += 1
        if level == "ERROR":
            error_lines.append(line)
    return dict(counts), error_lines


def detect_error_spike(counts, threshold=ERROR_THRESHOLD):
    """True when ERROR lines in one window reach the threshold."""
    return counts.get("ERROR", 0) >= threshold
