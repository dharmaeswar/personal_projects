import pytest

from payments_api.vaults import Vault, reconcile


def test_first_deposit_at_par():
    v = Vault("alpha")
    r = v.deposit(100_000, key="d1")
    assert r["shares"] == 100_000 and r["nav"] == 1.0
    assert v.nav_per_share == 1.0


def test_deposit_after_gain_priced_at_nav():
    v = Vault("alpha")
    v.deposit(100_000, key="d1")
    v.mark_to_market({"lending": 110_000})          # +10%
    r = v.deposit(11_000, key="d2")
    assert r["nav"] == pytest.approx(1.10)
    assert r["shares"] == pytest.approx(10_000)


def test_deposit_idempotent_under_redelivery():
    v = Vault("alpha")
    v.deposit(50_000, key="d1")
    again = v.deposit(50_000, key="d1")
    assert again["duplicate"] is True
    assert v.total_assets == 50_000                 # not double-counted


def test_withdraw_returns_nav_value_and_is_idempotent():
    v = Vault("alpha")
    v.deposit(100_000, key="d1")
    v.mark_to_market({"lending": 120_000})
    r = v.withdraw(10_000, key="w1")
    assert r["amount"] == pytest.approx(12_000)
    assert v.withdraw(10_000, key="w1")["duplicate"] is True
    assert v.shares_outstanding == 90_000


def test_withdraw_more_than_outstanding_rejected():
    v = Vault("alpha")
    v.deposit(1_000, key="d1")
    with pytest.raises(ValueError):
        v.withdraw(2_000, key="w1")


def test_management_fee_accrues_pro_rata():
    v = Vault("alpha", mgmt_fee_annual=0.02)
    v.deposit(365_000, key="d1")
    fees = v.accrue_fees(days=1)
    assert fees["management_fee"] == pytest.approx(20.0)
    assert fees["performance_fee"] == 0.0           # NAV at high-water mark


def test_performance_fee_only_above_high_water_mark():
    v = Vault("alpha", mgmt_fee_annual=0.0, perf_fee=0.20)
    v.deposit(100_000, key="d1")
    v.mark_to_market({"lending": 110_000})          # NAV 1.10
    fees = v.accrue_fees(days=30)
    assert fees["performance_fee"] == pytest.approx(2_000)   # 20% of 10k gain
    assert v.accrue_fees(days=30)["performance_fee"] == 0.0  # HWM moved up


def test_rebalance_plan_skips_within_tolerance():
    v = Vault("alpha")
    v.deposit(100_000, key="d1")
    v.mark_to_market({"lending": 61_000, "basis": 39_000})
    v.targets = {"lending": 0.60, "basis": 0.40}
    assert v.rebalance_plan(tolerance=0.02) == []   # 1% drift: no churn
    v.mark_to_market({"lending": 70_000, "basis": 30_000})
    plan = {p["strategy"]: p["delta_usd"] for p in v.rebalance_plan()}
    assert plan == {"lending": -10_000, "basis": 10_000}


def test_rebalance_targets_must_sum_to_one():
    v = Vault("alpha")
    v.deposit(1_000, key="d1")
    v.mark_to_market({"lending": 1_000})
    v.targets = {"lending": 0.5}
    with pytest.raises(ValueError):
        v.rebalance_plan()


def test_reconcile_clean_and_breaks():
    ledger = {"lending": 60_000, "basis": 40_000}
    feed = [{"strategy": "lending", "value_usd": 60_000},
            {"strategy": "basis", "value_usd": 39_500},
            {"strategy": "options", "value_usd": 5_000}]
    out = reconcile(ledger, feed)
    assert out["matched"] == ["lending"] and out["clean"] is False
    kinds = {b["strategy"]: b["kind"] for b in out["breaks"]}
    assert kinds == {"basis": "value_mismatch", "options": "extra_in_feed"}
    clean = reconcile(ledger, [{"strategy": k, "value_usd": v}
                                for k, v in ledger.items()])
    assert clean["clean"] is True


def test_reconcile_missing_in_feed_and_dedupe():
    out = reconcile({"lending": 10.0},
                    [{"strategy": "lending", "value_usd": 9.0},
                     {"strategy": "lending", "value_usd": 10.0}])  # last wins
    assert out["clean"] is True
    out = reconcile({"lending": 10.0}, [])
    assert out["breaks"][0]["kind"] == "missing_in_feed"
