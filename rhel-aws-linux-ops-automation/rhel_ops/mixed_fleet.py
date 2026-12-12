"""Mixed Linux/Windows fleet triage and rotating-shift handover.

Added Dec 12, 2026 for the SIG Associate Linux/Windows Engineer,
Platform Services application (req 15710, Bala Cynwyd PA). It models the
operations logic of a platform-services rotation: a mixed Linux/Windows
host fleet, health checks over synthetic samples, a severity-ordered
triage queue, and daily rotating-shift assignment (Production Lead
7:00-16:00, core 9:00-18:00, Late Support 11:00-20:00) with handover
notes between shifts.

Honest scope: plain Python over synthetic data. It does not administer
real Linux or Windows servers, run PowerShell/Bash on real hosts, or
touch any real trading infrastructure.
"""

from dataclasses import dataclass, field

OSES = ("linux", "windows")
SHIFTS = {
    "production_lead": (7, 16),
    "core": (9, 18),
    "late_support": (11, 20),
}
THRESHOLDS = {"cpu_percent": 85.0, "memory_percent": 90.0, "disk_percent": 85.0}


@dataclass
class Host:
    hostname: str
    os_name: str
    role: str = "compute"

    def __post_init__(self):
        if self.os_name not in OSES:
            raise ValueError(f"os_name must be one of {OSES}, got {self.os_name!r}")
        if not self.hostname.strip():
            raise ValueError("hostname must not be empty")


@dataclass
class HealthSample:
    hostname: str
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    services_down: list = field(default_factory=list)

    def __post_init__(self):
        for name in THRESHOLDS:
            value = getattr(self, name)
            if not 0.0 <= value <= 100.0:
                raise ValueError(f"{name} must be 0-100, got {value}")


@dataclass
class TriageItem:
    hostname: str
    os_name: str
    severity: str  # critical | warning
    reason: str


class MixedFleet:
    """Registry + health triage for a mixed Linux/Windows fleet."""

    def __init__(self):
        self._hosts = {}

    def add_host(self, host):
        if host.hostname in self._hosts:
            raise ValueError(f"duplicate hostname {host.hostname!r}")
        self._hosts[host.hostname] = host
        return host

    def counts_by_os(self):
        counts = {os_name: 0 for os_name in OSES}
        for host in self._hosts.values():
            counts[host.os_name] += 1
        return counts

    def triage(self, samples):
        """Return severity-ordered triage items (critical first)."""
        items = []
        for sample in samples:
            host = self._hosts.get(sample.hostname)
            if host is None:
                raise ValueError(f"unknown hostname {sample.hostname!r}")
            for metric, threshold in THRESHOLDS.items():
                value = getattr(sample, metric)
                if value >= threshold:
                    severity = "critical" if value >= threshold + 10 else "warning"
                    items.append(TriageItem(
                        sample.hostname, host.os_name, severity,
                        f"{metric} {value:.0f}% >= {threshold:.0f}% threshold"))
            for service in sample.services_down:
                items.append(TriageItem(
                    sample.hostname, host.os_name, "critical",
                    f"service down: {service}"))
        rank = {"critical": 0, "warning": 1}
        return sorted(items, key=lambda i: (rank[i.severity], i.hostname, i.reason))


def assign_shifts(engineers, day_index):
    """Rotate engineers through shifts; exactly one lead and one late.

    Engineers rotate daily by ``day_index`` so the Production Lead and
    Late Support roles move through the team; everyone else works core.
    """
    if len(engineers) < 3:
        raise ValueError("need at least 3 engineers for lead/core/late rotation")
    if len(set(engineers)) != len(engineers):
        raise ValueError("engineer names must be unique")
    n = len(engineers)
    lead = engineers[day_index % n]
    late = engineers[(day_index + 1) % n]
    roster = {}
    for name in engineers:
        if name == lead:
            roster[name] = "production_lead"
        elif name == late:
            roster[name] = "late_support"
        else:
            roster[name] = "core"
    return roster


def shift_covering(hour):
    """Shifts on duty at a given hour (0-23), in start-time order."""
    if not 0 <= hour <= 23:
        raise ValueError(f"hour must be 0-23, got {hour}")
    return [name for name, (start, end) in SHIFTS.items() if start <= hour < end]


def handover_note(from_shift, to_shift, open_items):
    """Plain-text handover listing open triage items for the next shift."""
    for shift in (from_shift, to_shift):
        if shift not in SHIFTS:
            raise ValueError(f"unknown shift {shift!r}")
    lines = [f"Handover {from_shift} -> {to_shift}: {len(open_items)} open item(s)"]
    for item in open_items:
        lines.append(
            f"- [{item.severity}] {item.hostname} ({item.os_name}): {item.reason}")
    if not open_items:
        lines.append("- fleet healthy, nothing open")
    return "\n".join(lines)
