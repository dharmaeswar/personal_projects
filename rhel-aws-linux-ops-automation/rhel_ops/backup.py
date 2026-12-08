"""Backup / DR verification: snapshot schedule, RPO and restore-test recency.

A backup policy states how often snapshots run (hours), the recovery point
objective (max acceptable age of the last successful backup, hours) and how
recently a restore test must have passed (days). Verification is pure date
arithmetic over supplied ages — no real backup system is touched.
"""


from dataclasses import dataclass


@dataclass
class BackupPolicy:
    name: str
    snapshot_interval_hours: int
    rpo_hours: int
    restore_test_max_age_days: int

    def __post_init__(self):
        if self.snapshot_interval_hours <= 0:
            raise ValueError("snapshot interval must be positive")
        if self.rpo_hours <= 0:
            raise ValueError("RPO must be positive")
        if self.restore_test_max_age_days <= 0:
            raise ValueError("restore-test window must be positive")


@dataclass
class BackupState:
    hostname: str
    last_backup_age_hours: float
    last_restore_test_age_days: float
    snapshots_kept: int


def verify_backup(policy, state):
    """Return a list of (check, passed, detail) rows for one host."""
    rows = []
    rows.append((
        "snapshot-schedule-present",
        policy.snapshot_interval_hours <= policy.rpo_hours,
        f"snapshot every {policy.snapshot_interval_hours}h, "
        f"RPO {policy.rpo_hours}h",
    ))
    rows.append((
        "last-backup-inside-rpo",
        state.last_backup_age_hours <= policy.rpo_hours,
        f"last backup {state.last_backup_age_hours}h ago, "
        f"RPO {policy.rpo_hours}h",
    ))
    rows.append((
        "restore-test-current",
        state.last_restore_test_age_days <= policy.restore_test_max_age_days,
        f"last restore test {state.last_restore_test_age_days}d ago, "
        f"limit {policy.restore_test_max_age_days}d",
    ))
    rows.append((
        "snapshots-retained",
        state.snapshots_kept >= 3,
        f"{state.snapshots_kept} snapshots retained (need 3)",
    ))
    return rows


def backup_report(policy, states):
    """Compliance report across hosts: per-host pass/fail and totals."""
    per_host = {}
    for state in states:
        rows = verify_backup(policy, state)
        per_host[state.hostname] = {
            "passed": all(ok for _, ok, _ in rows),
            "failed_checks": [name for name, ok, _ in rows if not ok],
            "rows": rows,
        }
    compliant = sum(1 for h in per_host.values() if h["passed"])
    return {
        "policy": policy.name,
        "hosts": len(states),
        "compliant": compliant,
        "non_compliant": len(states) - compliant,
        "per_host": per_host,
    }
