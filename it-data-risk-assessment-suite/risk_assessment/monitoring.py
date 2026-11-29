"""Continuous monitoring: key risk indicators (KRIs) tracked over
periods, with threshold breaches and trend detection.

A KRI is a measurable signal (e.g. share of critical vulnerabilities
past their patch deadline). A breach is raised when a period value
crosses its threshold; a trend warning is raised when the last three
periods move steadily in the wrong direction even before a breach.
"""

from dataclasses import dataclass, field


@dataclass
class KRI:
    kri_id: str
    name: str
    domain: str
    threshold: float
    direction: str  # "high-is-bad" or "low-is-bad"
    values: list = field(default_factory=list)  # oldest -> newest

    def breached(self):
        if not self.values:
            return False
        latest = self.values[-1]
        return latest > self.threshold if self.direction == "high-is-bad" \
            else latest < self.threshold

    def worsening_trend(self):
        """True when the last three periods move steadily the wrong way."""
        if len(self.values) < 3:
            return False
        last3 = self.values[-3:]
        if self.direction == "high-is-bad":
            return last3[0] < last3[1] < last3[2]
        return last3[0] > last3[1] > last3[2]


@dataclass
class MonitoringAlert:
    kri_id: str
    kind: str  # "Breach" or "Trend"
    detail: str


def monitor(kris):
    """Check every KRI; returns alerts sorted breach-first, then trend."""
    alerts = []
    for kri in kris:
        if kri.breached():
            alerts.append(MonitoringAlert(
                kri.kri_id, "Breach",
                "%s latest %.2f vs threshold %.2f (%s)"
                % (kri.name, kri.values[-1], kri.threshold, kri.direction)))
        elif kri.worsening_trend():
            alerts.append(MonitoringAlert(
                kri.kri_id, "Trend",
                "%s worsening over the last three periods: %s"
                % (kri.name, ", ".join("%.2f" % v for v in kri.values[-3:]))))
    alerts.sort(key=lambda a: (0 if a.kind == "Breach" else 1, a.kri_id))
    return alerts
