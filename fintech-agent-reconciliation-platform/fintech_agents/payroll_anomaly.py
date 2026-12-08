"""Payroll anomaly checks — the payroll step in the Finance Operations
platform.

Before a payroll run is released, every pay record is checked against
the prior period and the employee roster. A flagged record is held for
a human with the exact rule that caught it; clean records pass through.
All data is synthetic and local.
"""

from __future__ import annotations

from dataclasses import dataclass, field

GROSS_CHANGE_PCT = 0.25  # 25% gross-pay move vs prior period flags
OVERTIME_SHARE = 0.40  # overtime over 40% of hours flags
OVERTIME_SPIKE_HOURS = 20  # 20+ extra overtime hours vs prior flags


@dataclass(frozen=True)
class PayRecord:
    employee_id: str
    name: str
    period: str  # YYYY-MM
    gross_minor: int  # cents
    net_minor: int  # cents
    hours: float
    overtime_hours: float
    status: str = "active"  # active | terminated
    bank_account_last4: str = ""


@dataclass
class PayrollAnomaly:
    record: PayRecord
    rule: str  # duplicate_payment | negative_net | gross_jump
    #        | overtime_spike | terminated_paid | missing_bank
    detail: str
    severity: str = "review"  # review | hold


@dataclass
class PayrollCheckResult:
    anomalies: list[PayrollAnomaly] = field(default_factory=list)
    checked: int = 0

    @property
    def held(self) -> int:
        return sum(1 for a in self.anomalies if a.severity == "hold")

    @property
    def clean(self) -> int:
        flagged_ids = {a.record.employee_id for a in self.anomalies}
        return self.checked - len(flagged_ids)


def check_payroll(current: list[PayRecord],
                  prior: list[PayRecord]) -> PayrollCheckResult:
    """Check one payroll period against the prior period."""
    prior_by_emp = {r.employee_id: r for r in prior}
    seen: set[tuple[str, str]] = set()
    anomalies: list[PayrollAnomaly] = []
    for rec in current:
        key = (rec.employee_id, rec.period)
        if key in seen:
            anomalies.append(PayrollAnomaly(
                rec, "duplicate_payment",
                f"second payment for {rec.employee_id} in {rec.period}",
                severity="hold"))
            continue
        seen.add(key)
        if rec.net_minor <= 0:
            anomalies.append(PayrollAnomaly(
                rec, "negative_net",
                f"net pay ${rec.net_minor / 100:,.2f} is not positive",
                severity="hold"))
        if not rec.bank_account_last4:
            anomalies.append(PayrollAnomaly(
                rec, "missing_bank",
                f"no bank account on file for {rec.employee_id}",
                severity="hold"))
        if rec.status == "terminated":
            anomalies.append(PayrollAnomaly(
                rec, "terminated_paid",
                f"{rec.employee_id} is terminated but paid in "
                f"{rec.period}",
                severity="hold"))
        prev = prior_by_emp.get(rec.employee_id)
        if prev is not None and prev.gross_minor > 0:
            change = (rec.gross_minor - prev.gross_minor) / prev.gross_minor
            if abs(change) > GROSS_CHANGE_PCT:
                anomalies.append(PayrollAnomaly(
                    rec, "gross_jump",
                    f"gross ${rec.gross_minor / 100:,.2f} vs prior "
                    f"${prev.gross_minor / 100:,.2f} "
                    f"({change:+.1%})"))
        if rec.hours > 0 and rec.overtime_hours / rec.hours > OVERTIME_SHARE:
            anomalies.append(PayrollAnomaly(
                rec, "overtime_spike",
                f"overtime {rec.overtime_hours:.0f}h is "
                f"{rec.overtime_hours / rec.hours:.0%} of "
                f"{rec.hours:.0f}h worked"))
        elif prev is not None:
            extra = rec.overtime_hours - prev.overtime_hours
            if extra >= OVERTIME_SPIKE_HOURS:
                anomalies.append(PayrollAnomaly(
                    rec, "overtime_spike",
                    f"overtime up {extra:.0f}h vs prior period "
                    f"({prev.overtime_hours:.0f}h)"))
    return PayrollCheckResult(anomalies=anomalies, checked=len(current))
