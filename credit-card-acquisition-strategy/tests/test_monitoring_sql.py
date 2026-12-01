"""Tests for segment monitoring and the SQL reconciliation."""
from card_strategy.monitoring import drift_flags, segment_report
from card_strategy.portfolio import generate_applications
from card_strategy.sql_checks import check_aggregates, sql_segment_aggregates
from card_strategy.strategy import CHAMPION_POLICY, run_strategy


def _book(n=1000, seed=42):
    apps = generate_applications(n, seed=seed)
    return apps, run_strategy(apps, CHAMPION_POLICY)


def test_segment_report_totals_match_portfolio():
    apps, decisions = _book()
    report = segment_report(decisions, apps)
    assert sum(r["applications"] for r in report) == len(apps)
    assert sum(r["approved"] for r in report) == sum(
        d["approved"] for d in decisions
    )
    assert {r["segment"] for r in report} == {
        "Prime", "Near-prime", "Subprime",
    }


def test_loss_rate_breach_flags_high_loss_segment():
    apps, decisions = _book()
    report = segment_report(decisions, apps)
    for row in report:
        assert row["loss_rate_breach"] == (row["loss_rate"] > 0.03)


def test_net_revenue_equals_interest_less_chargeoffs():
    apps, decisions = _book()
    for row in segment_report(decisions, apps):
        assert row["net_revenue"] == round(
            row["interest_income"] - row["charge_offs"], 2
        )


def test_drift_flags_detect_large_approval_moves():
    apps, decisions = _book()
    current = segment_report(decisions, apps)
    baseline = [
        {**row, "approval_rate": row["approval_rate"] + 0.10}
        for row in current
    ]
    flags = drift_flags(current, baseline)
    assert all(f["drift_flag"] for f in flags)
    assert all(f["approval_rate_change_pp"] == -10.0 for f in flags)


def test_sql_aggregates_match_python_report():
    apps, decisions = _book()
    report = segment_report(decisions, apps)
    assert check_aggregates(apps, decisions, report) == []


def test_sql_segment_counts_are_complete():
    apps, decisions = _book(500, seed=5)
    from card_strategy.sql_checks import load_into_sqlite

    conn = load_into_sqlite(apps, decisions)
    try:
        sql = sql_segment_aggregates(conn)
    finally:
        conn.close()
    assert sum(v["applications"] for v in sql.values()) == 500
