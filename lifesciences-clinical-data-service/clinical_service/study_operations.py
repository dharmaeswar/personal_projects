"""Synthetic study-operations and interface-spec checks.

Portfolio layer for clinical data systems work: study startup / conduct /
close-out milestone tracking, CDASH/SDTM-inspired interface specification
validation (naming only -- not CDISC production work), and operational
decision-support summaries. All data is synthetic.
"""
from dataclasses import dataclass

PHASES = ("startup", "conduct", "closeout")
ALLOWED_TYPES = {"char", "num", "date"}


@dataclass(frozen=True)
class Milestone:
    study: str
    phase: str
    name: str
    planned_day: int
    actual_day: int | None


@dataclass(frozen=True)
class InterfaceField:
    domain: str
    variable: str
    label: str
    data_type: str
    required: bool


def validate_interface_spec(fields):
    """Return list of spec problems; empty means the spec is clean."""
    problems = []
    seen = set()
    for f in fields:
        key = (f.domain, f.variable)
        if key in seen:
            problems.append(f"duplicate field {f.domain}.{f.variable}")
        seen.add(key)
        if not f.domain.isupper() or len(f.domain) > 4:
            problems.append(f"domain not short uppercase: {f.domain}")
        if not f.variable.isupper() or not f.variable.replace("_", "").isalnum():
            problems.append(f"variable not uppercase alnum: {f.variable}")
        if f.data_type not in ALLOWED_TYPES:
            problems.append(f"bad type {f.data_type} for {f.variable}")
        if not f.label.strip():
            problems.append(f"missing label for {f.variable}")
    return problems


def phase_summary(milestones):
    """Per-phase counts: total, done, late, on-time rate for done items."""
    out = {}
    for phase in PHASES:
        items = [m for m in milestones if m.phase == phase]
        done = [m for m in items if m.actual_day is not None]
        late = [m for m in done if m.actual_day > m.planned_day]
        out[phase] = {
            "total": len(items),
            "done": len(done),
            "late": len(late),
            "on_time_rate": (len(done) - len(late)) / len(done) if done else None,
        }
    return out


def decision_support(milestones):
    """Operational flags: overdue open items and phases below 80% on-time."""
    flags = []
    for m in milestones:
        if m.actual_day is None:
            flags.append(f"open: {m.study} {m.phase} {m.name}")
    for phase, s in phase_summary(milestones).items():
        if s["on_time_rate"] is not None and s["on_time_rate"] < 0.8:
            flags.append(f"phase {phase} on-time rate {s['on_time_rate']:.0%} below 80%")
    return flags


def seed_milestones():
    rows = [
        ("ST-101", "startup", "protocol approved", 10, 9),
        ("ST-101", "startup", "first site activated", 30, 34),
        ("ST-101", "conduct", "enrollment complete", 180, 175),
        ("ST-101", "conduct", "database lock", 300, None),
        ("ST-102", "startup", "protocol approved", 10, 10),
        ("ST-102", "closeout", "final report", 400, None),
    ]
    return [Milestone(*r) for r in rows]


def seed_spec():
    return [
        InterfaceField("DM", "USUBJID", "Unique subject identifier", "char", True),
        InterfaceField("DM", "AGE", "Age", "num", False),
        InterfaceField("LB", "LBTESTCD", "Lab test code", "char", True),
        InterfaceField("LB", "LBORRES", "Lab result", "num", False),
        InterfaceField("AE", "AESTDTC", "Adverse event start date", "date", True),
    ]
