"""Mart tests: grain, reconciliation to the fact, DQ mart fidelity, idempotency."""
import sqlite3

import pytest

from src.loader import load_reference_data, load_usage_events
from src.marts import build_marts
from src.model import init_warehouse
from src.quality import run_all_checks

ACCOUNTS = [{"account_id": "ACCT-1", "account_name": "A", "account_type": "production",
             "owner_team": "t1", "created_date": "2024-01-01"},
            {"account_id": "ACCT-2", "account_name": "B", "account_type": "development",
             "owner_team": "t2", "created_date": "2024-02-01"}]
REGIONS = [{"region_code": "us-east-1", "region_name": "US East", "country": "United States"},
           {"region_code": "eu-west-1", "region_name": "EU West", "country": "Ireland"}]


def _event(eid, date="2026-11-03", tier="standard", cost=4.2, qty=10.0,
           account="ACCT-1", region="us-east-1", code="COMPUTE"):
    return {"event_id": eid, "account_id": account, "service_code": code,
            "service_name": "Compute Service", "tier": tier, "pricing_model": "on-demand",
            "region_code": region, "usage_date": date,
            "usage_qty": qty, "cost_usd": cost, "unit": "vCPU-hours"}


@pytest.fixture
def conn(tmp_path):
    c = init_warehouse(str(tmp_path / "test.db"))
    load_reference_data(c, ACCOUNTS, REGIONS)
    events = [_event("E1"), _event("E2", date="2026-11-04"),
              _event("E3", date="2026-11-04", tier="premium", cost=9.0, qty=5.0,
                     account="ACCT-2", region="eu-west-1"),
              _event("E4", date="2026-11-05", cost=2.0, qty=4.0)]
    load_usage_events(c, events, "b1")
    yield c
    c.close()


def _build(conn):
    checks = run_all_checks(conn, run_date="2026-11-06")
    return build_marts(conn, checks, "2026-11-06"), checks


def test_adoption_mart_grain_unique(conn):
    counts, _ = _build(conn)
    # standard/us-east-1 (E1, E2, E4 — E2 resolves to the version in force
    # when it loaded) and premium/eu-west-1 (E3)
    assert counts["mart_service_adoption"] == 2
    dupes = conn.execute(
        """SELECT COUNT(*) n FROM (
               SELECT year, month, service_code, tier, region_code
               FROM mart_service_adoption
               GROUP BY 1, 2, 3, 4, 5 HAVING COUNT(*) > 1)""").fetchone()["n"]
    assert dupes == 0


def test_adoption_mart_reconciles_to_fact(conn):
    _build(conn)
    fact_total = conn.execute(
        "SELECT SUM(cost_usd) t FROM fact_service_usage").fetchone()["t"]
    mart_total = conn.execute(
        "SELECT SUM(total_cost_usd) t FROM mart_service_adoption").fetchone()["t"]
    assert mart_total == pytest.approx(fact_total)
    fact_qty = conn.execute(
        "SELECT SUM(usage_qty) t FROM fact_service_usage").fetchone()["t"]
    mart_qty = conn.execute(
        "SELECT SUM(total_usage) t FROM mart_service_adoption").fetchone()["t"]
    assert mart_qty == pytest.approx(fact_qty)


def test_cost_by_tier_shares_sum_to_100(conn):
    _build(conn)
    total = conn.execute(
        "SELECT SUM(pct_of_total_cost) t FROM mart_cost_by_tier").fetchone()["t"]
    assert total == pytest.approx(100.0, abs=0.05)
    rows = conn.execute("SELECT tier, account_type FROM mart_cost_by_tier").fetchall()
    assert {tuple(r) for r in rows} == {("standard", "production"),
                                        ("premium", "development")}


def test_quality_mart_matches_checks_run(conn):
    _, checks = _build(conn)
    rows = conn.execute(
        "SELECT check_name, passed FROM mart_data_quality").fetchall()
    assert len(rows) == len(checks) == 5
    by_name = {r["check_name"]: r["passed"] for r in rows}
    for c in checks:
        assert by_name[c["name"]] == (1 if c["passed"] else 0)
    assert all(by_name.values())  # sample data passes every check


def test_marts_rebuild_is_idempotent(conn):
    counts1, _ = _build(conn)
    counts2, _ = _build(conn)
    assert counts1 == counts2
    assert counts2["mart_service_adoption"] == 2
    assert counts2["mart_data_quality"] == 5


def test_marts_build_on_empty_warehouse():
    c = init_warehouse(":memory:")
    counts = build_marts(c, run_all_checks(c, run_date="2026-11-06"), "2026-11-06")
    assert counts == {"mart_service_adoption": 0, "mart_cost_by_tier": 0,
                      "mart_data_quality": 5}
    c.close()
