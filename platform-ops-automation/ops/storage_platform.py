"""SAN storage platform: capacity planning, performance benchmarks, and
disaster-recovery / backup validation for enterprise compute, storage, and
virtualization platforms.

Added Dec 9, 2026, for a Marathon Petroleum Senior Platforms Engineer,
Compute, Storage & Virtualization application. The posting asks for SAN
storage design, performance and capacity management, backup and disaster
recovery, Infrastructure as Code, and CI/CD-driven platform automation.

Everything here runs on synthetic input data only. No real SAN array,
storage hardware, or backup system is contacted, and no production
storage-engineering experience is claimed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


def _parse(value):
    if isinstance(value, date):
        return value
    year, month, day = (int(part) for part in value.split("-"))
    return date(year, month, day)


# ---------------------------------------------------------------------------
# Storage pools / capacity planning
# ---------------------------------------------------------------------------

@dataclass
class StoragePool:
    """One SAN storage pool.

    ``total_tb`` / ``used_tb`` are the pool size and current use.
    ``iops_capacity`` / ``observed_iops`` are the rated and measured
    throughput. ``latency_ms`` / ``latency_budget_ms`` are the measured
    average latency and its budget. ``growth_tb_per_day`` is the recent
    average daily growth used to forecast when the pool fills.
    """

    name: str
    total_tb: float
    used_tb: float
    iops_capacity: int
    observed_iops: int
    latency_ms: float
    latency_budget_ms: float
    growth_tb_per_day: float = 0.0

    def __post_init__(self) -> None:
        if self.total_tb <= 0:
            raise ValueError("total_tb must be positive")
        if not 0 <= self.used_tb <= self.total_tb:
            raise ValueError("used_tb must be between 0 and total_tb")
        if self.iops_capacity <= 0 or self.observed_iops < 0:
            raise ValueError("IOPS values must be non-negative with capacity > 0")
        if self.growth_tb_per_day < 0:
            raise ValueError("growth_tb_per_day must be non-negative")

    @property
    def utilization(self) -> float:
        """Fraction of the pool currently used (0-1)."""
        return self.used_tb / self.total_tb

    @property
    def headroom_tb(self) -> float:
        """Free capacity in TB."""
        return self.total_tb - self.used_tb

    @property
    def iops_headroom(self) -> float:
        """Fraction of rated IOPS still available (0-1)."""
        return 1.0 - self.observed_iops / self.iops_capacity

    def days_to_threshold(self, threshold: float = 0.85) -> float | None:
        """Days until the pool reaches ``threshold`` utilization at the
        current growth rate, or None when it never reaches it (no growth
        or already at/above the threshold with no growth)."""
        if self.utilization >= threshold:
            return 0.0
        if self.growth_tb_per_day <= 0:
            return None
        return (threshold * self.total_tb - self.used_tb) / self.growth_tb_per_day


def benchmark_check(pool: StoragePool) -> list[dict]:
    """Performance benchmark checks for one pool. Returns check dicts
    with `name`, `status` ("pass"/"warn"/"fail"), and `detail`."""
    checks = []
    if pool.observed_iops > pool.iops_capacity:
        status, detail = "fail", "observed IOPS exceed rated capacity"
    elif pool.iops_headroom < 0.2:
        status, detail = "warn", "IOPS headroom under 20%"
    else:
        status, detail = "pass", "IOPS headroom adequate"
    checks.append({
        "name": f"{pool.name}-iops",
        "status": status,
        "detail": f"{pool.observed_iops}/{pool.iops_capacity} IOPS — {detail}",
    })
    if pool.latency_ms > pool.latency_budget_ms:
        status = "fail"
    elif pool.latency_ms > 0.8 * pool.latency_budget_ms:
        status = "warn"
    else:
        status = "pass"
    checks.append({
        "name": f"{pool.name}-latency",
        "status": status,
        "detail": f"{pool.latency_ms} ms vs {pool.latency_budget_ms} ms budget",
    })
    return checks


def capacity_plan(pools, horizon_days: int = 90,
                  threshold: float = 0.85) -> list[dict]:
    """Capacity plan for each pool over ``horizon_days``. Each row gives
    utilization, days to the threshold, and an action: "ok" (no action
    inside the horizon), "plan-expansion" (threshold reached inside the
    horizon), or "urgent" (already at/above the threshold)."""
    plan = []
    for pool in pools:
        days = pool.days_to_threshold(threshold)
        if pool.utilization >= threshold:
            action = "urgent"
        elif days is not None and days <= horizon_days:
            action = "plan-expansion"
        else:
            action = "ok"
        plan.append({
            "pool": pool.name,
            "utilization": round(pool.utilization, 3),
            "headroom_tb": round(pool.headroom_tb, 1),
            "days_to_threshold": None if days is None else round(days, 1),
            "action": action,
        })
    return plan


# ---------------------------------------------------------------------------
# Backup / disaster recovery validation
# ---------------------------------------------------------------------------

@dataclass
class BackupPlan:
    """Backup and disaster-recovery plan for one platform.

    ``rpo_hours`` is the recovery-point objective; backups must run at
    least that often. ``rto_hours`` is the recovery-time objective;
    replication lag must stay well inside it.
    """

    name: str
    rpo_hours: float
    backup_interval_hours: float
    last_verified: str | date
    last_restore_test: str | date
    replication_lag_minutes: float
    rto_hours: float
    last_failover_test: str | date


def validate_backup_plan(plan: BackupPlan, today,
                         max_verify_age_days: int = 7,
                         max_restore_test_age_days: int = 90,
                         max_failover_test_age_days: int = 90) -> list[dict]:
    """Validate a backup / DR plan against its RPO and RTO. Returns check
    dicts with `name`, `status` ("pass"/"fail"), and `detail`."""
    checks = []
    checks.append({
        "name": f"{plan.name}-backup-interval-meets-rpo",
        "status": "pass" if plan.backup_interval_hours <= plan.rpo_hours else "fail",
        "detail": f"backups every {plan.backup_interval_hours}h vs RPO {plan.rpo_hours}h",
    })
    verify_age = (today - _parse(plan.last_verified)).days
    checks.append({
        "name": f"{plan.name}-backup-verified",
        "status": "pass" if verify_age <= max_verify_age_days else "fail",
        "detail": f"backup last verified {verify_age} days ago (limit {max_verify_age_days})",
    })
    restore_age = (today - _parse(plan.last_restore_test)).days
    checks.append({
        "name": f"{plan.name}-restore-tested",
        "status": "pass" if restore_age <= max_restore_test_age_days else "fail",
        "detail": f"last restore test {restore_age} days ago (limit {max_restore_test_age_days})",
    })
    lag_ok = plan.replication_lag_minutes <= plan.rto_hours * 60
    checks.append({
        "name": f"{plan.name}-replication-lag-within-rto",
        "status": "pass" if lag_ok else "fail",
        "detail": f"replication lag {plan.replication_lag_minutes} min vs RTO {plan.rto_hours}h",
    })
    failover_age = (today - _parse(plan.last_failover_test)).days
    checks.append({
        "name": f"{plan.name}-failover-tested",
        "status": "pass" if failover_age <= max_failover_test_age_days else "fail",
        "detail": f"last failover test {failover_age} days ago (limit {max_failover_test_age_days})",
    })
    return checks


# ---------------------------------------------------------------------------
# Demo data and report
# ---------------------------------------------------------------------------

def demo_pools() -> list[StoragePool]:
    """Synthetic SAN pools for the demo run."""
    return [
        StoragePool("san-prod-a", total_tb=500.0, used_tb=310.0,
                    iops_capacity=120000, observed_iops=74000,
                    latency_ms=1.8, latency_budget_ms=3.0,
                    growth_tb_per_day=1.5),
        StoragePool("san-prod-b", total_tb=800.0, used_tb=690.0,
                    iops_capacity=200000, observed_iops=172000,
                    latency_ms=2.6, latency_budget_ms=3.0,
                    growth_tb_per_day=2.5),
        StoragePool("san-archive", total_tb=2000.0, used_tb=900.0,
                    iops_capacity=40000, observed_iops=12000,
                    latency_ms=4.5, latency_budget_ms=8.0,
                    growth_tb_per_day=0.0),
    ]


def demo_backup_plan() -> BackupPlan:
    """Synthetic backup / DR plan for the demo run."""
    return BackupPlan(
        name="midstream-platform",
        rpo_hours=4.0,
        backup_interval_hours=2.0,
        last_verified="2026-12-08",
        last_restore_test="2026-11-15",
        replication_lag_minutes=18.0,
        rto_hours=8.0,
        last_failover_test="2026-09-01",
    )


def storage_report(pools, plan: BackupPlan, today) -> str:
    """One-page text report: capacity plan, benchmarks, backup/DR checks."""
    lines = ["Storage platform report", "======================="]
    lines.append("\nCapacity plan (90-day horizon, 85% threshold):")
    for row in capacity_plan(pools):
        lines.append(
            f"  {row['pool']}: {row['utilization']*100:.1f}% used, "
            f"{row['headroom_tb']} TB free, "
            f"threshold in {row['days_to_threshold']} days — {row['action']}"
        )
    lines.append("\nPerformance benchmarks:")
    for pool in pools:
        for check in benchmark_check(pool):
            lines.append(f"  [{check['status']}] {check['name']}: {check['detail']}")
    lines.append("\nBackup / disaster recovery:")
    for check in validate_backup_plan(plan, today):
        lines.append(f"  [{check['status']}] {check['name']}: {check['detail']}")
    return "\n".join(lines) + "\n"
