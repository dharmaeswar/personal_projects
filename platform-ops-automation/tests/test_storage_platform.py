"""Tests for ops/storage_platform.py (demo project)."""

from datetime import date

import pytest

from ops.storage_platform import (
    BackupPlan,
    StoragePool,
    benchmark_check,
    capacity_plan,
    demo_backup_plan,
    demo_pools,
    storage_report,
    validate_backup_plan,
)

TODAY = date(2026, 12, 9)


def _pool(**over):
    base = dict(
        name="san-test", total_tb=100.0, used_tb=50.0,
        iops_capacity=10000, observed_iops=4000,
        latency_ms=1.0, latency_budget_ms=3.0,
        growth_tb_per_day=1.0,
    )
    base.update(over)
    return StoragePool(**base)


def _plan(**over):
    base = dict(
        name="platform", rpo_hours=4.0, backup_interval_hours=2.0,
        last_verified="2026-12-08", last_restore_test="2026-11-15",
        replication_lag_minutes=18.0, rto_hours=8.0,
        last_failover_test="2026-11-20",
    )
    base.update(over)
    return BackupPlan(**base)


def test_utilization_and_headroom():
    pool = _pool(total_tb=200.0, used_tb=50.0)
    assert pool.utilization == pytest.approx(0.25)
    assert pool.headroom_tb == pytest.approx(150.0)


def test_days_to_threshold_with_growth():
    pool = _pool(total_tb=100.0, used_tb=50.0, growth_tb_per_day=1.0)
    assert pool.days_to_threshold(0.85) == pytest.approx(35.0)


def test_days_to_threshold_already_above():
    pool = _pool(total_tb=100.0, used_tb=90.0, growth_tb_per_day=1.0)
    assert pool.days_to_threshold(0.85) == 0.0


def test_days_to_threshold_no_growth_is_none():
    pool = _pool(total_tb=100.0, used_tb=50.0, growth_tb_per_day=0.0)
    assert pool.days_to_threshold(0.85) is None


def test_invalid_pool_rejected():
    with pytest.raises(ValueError):
        _pool(total_tb=0)
    with pytest.raises(ValueError):
        _pool(used_tb=150.0)
    with pytest.raises(ValueError):
        _pool(growth_tb_per_day=-1.0)


def test_benchmark_iops_pass_and_latency_pass():
    checks = {c["name"]: c["status"] for c in benchmark_check(_pool())}
    assert checks == {"san-test-iops": "pass", "san-test-latency": "pass"}


def test_benchmark_iops_over_capacity_fails():
    checks = {c["name"]: c["status"] for c in benchmark_check(_pool(observed_iops=11000))}
    assert checks["san-test-iops"] == "fail"


def test_benchmark_iops_low_headroom_warns():
    checks = {c["name"]: c["status"] for c in benchmark_check(_pool(observed_iops=9000))}
    assert checks["san-test-iops"] == "warn"


def test_benchmark_latency_over_budget_fails():
    checks = {c["name"]: c["status"] for c in benchmark_check(_pool(latency_ms=4.0))}
    assert checks["san-test-latency"] == "fail"


def test_capacity_plan_actions():
    rows = {r["pool"]: r["action"] for r in capacity_plan([
        _pool(name="ok-pool", used_tb=50.0, growth_tb_per_day=0.1),
        _pool(name="plan-pool", used_tb=80.0, growth_tb_per_day=1.0),
        _pool(name="urgent-pool", used_tb=90.0, growth_tb_per_day=0.0),
    ])}
    assert rows == {
        "ok-pool": "ok",
        "plan-pool": "plan-expansion",
        "urgent-pool": "urgent",
    }


def test_backup_plan_all_fresh_passes():
    checks = {c["name"]: c["status"] for c in validate_backup_plan(_plan(), TODAY)}
    assert all(status == "pass" for status in checks.values())


def test_backup_interval_longer_than_rpo_fails():
    checks = {c["name"]: c["status"] for c in validate_backup_plan(_plan(backup_interval_hours=8.0), TODAY)}
    assert checks["platform-backup-interval-meets-rpo"] == "fail"


def test_stale_backup_verification_fails():
    checks = {c["name"]: c["status"] for c in validate_backup_plan(_plan(last_verified="2026-11-01"), TODAY)}
    assert checks["platform-backup-verified"] == "fail"


def test_replication_lag_beyond_rto_fails():
    checks = {c["name"]: c["status"] for c in validate_backup_plan(_plan(replication_lag_minutes=600.0), TODAY)}
    assert checks["platform-replication-lag-within-rto"] == "fail"


def test_demo_report_flags_the_full_pool():
    report = storage_report(demo_pools(), demo_backup_plan(), TODAY)
    assert "san-prod-b" in report
    assert "urgent" in report  # san-prod-b is at 86.2% used
    assert "plan-expansion" in report  # san-prod-a hits 85% inside 90 days
    assert "fail" in report  # demo failover test is older than 90 days
