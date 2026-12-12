"""Tests for the interchange compliance monitoring module (Dec 12, 2026)."""
from decimal import Decimal

import pytest

from deal_pricing.interchange_compliance import (
    AssessedTxn, InterchangeRate, amount_outliers, check_assessments,
    classify, compliance_report, driver_monitor, remediation_queue, sql_kpis,
)

SCHEDULE = [
    InterchangeRate("consumer_credit", "retail", Decimal("165"), Decimal("0.10")),
    InterchangeRate("consumer_credit", "travel", Decimal("195"), Decimal("0.10")),
    InterchangeRate("debit_regulated", "retail", Decimal("5"), Decimal("0.21")),
]


def txn(tid, assessed, amount="100.00", client="Issuer A",
        program="consumer_credit", category="retail", month="2026-11"):
    return AssessedTxn(tid, client, program, category,
                       Decimal(amount), Decimal(assessed), month)


# Expected on $100 retail credit: 165bps = $1.65 + $0.10 = $1.75.

def test_expected_interchange_math():
    rate = SCHEDULE[0]
    assert rate.expected(Decimal("100.00")) == Decimal("1.75")
    assert SCHEDULE[2].expected(Decimal("100.00")) == Decimal("0.26")


def test_on_schedule_txn_not_flagged():
    assert check_assessments([txn("t1", "1.75")], SCHEDULE) == []


def test_over_assessment_flagged_with_variance():
    (e,) = check_assessments([txn("t1", "2.05")], SCHEDULE)  # travel rate used
    assert e.expected == Decimal("1.75")
    assert e.variance == Decimal("0.30")
    assert e.variance_bps == Decimal("30.00")
    assert e.cause == "rate_table_mismatch"


def test_under_assessment_flagged():
    (e,) = check_assessments([txn("t1", "1.60")], SCHEDULE)
    assert e.variance == Decimal("-0.15")
    assert e.cause == "under_assessment"


def test_rounding_within_tolerance_not_flagged():
    # $0.01 over on $100 = 1bp: inside both tolerances.
    assert check_assessments([txn("t1", "1.76")], SCHEDULE) == []


def test_unknown_program_category_raises():
    with pytest.raises(KeyError):
        check_assessments([txn("t1", "1.00", category="grocery")], SCHEDULE)


def test_negative_inputs_rejected():
    with pytest.raises(ValueError):
        InterchangeRate("p", "c", Decimal("-1"))
    with pytest.raises(ValueError):
        txn("t1", "1.00", amount="0")


def test_classify_codes():
    assert classify(Decimal("0"), Decimal("100")) == "on_schedule"
    assert classify(Decimal("0.30"), Decimal("100")) == "rate_table_mismatch"
    assert classify(Decimal("0.05"), Decimal("100")) == "over_assessment"
    assert classify(Decimal("-0.40"), Decimal("100")) == "downgrade_or_missing_fee"
    assert classify(Decimal("-0.05"), Decimal("100")) == "under_assessment"


def _batch():
    txns = []
    # Baseline month: 10 on-schedule retail credit txns for Issuer A.
    for i in range(10):
        txns.append(txn(f"b{i}", "1.75", month="2026-10"))
    # Current month: same, but 4 assessed at the travel rate.
    for i in range(10):
        txns.append(txn(f"c{i}", "2.05" if i < 4 else "1.75", month="2026-11"))
    # Issuer B debit, on schedule both months.
    for i in range(5):
        txns.append(txn(f"d{i}", "0.26", client="Issuer B",
                        program="debit_regulated", month="2026-10"))
        txns.append(txn(f"e{i}", "0.26", client="Issuer B",
                        program="debit_regulated", month="2026-11"))
    return txns


def test_driver_monitor_flags_rate_drift():
    rows = driver_monitor(_batch(), SCHEDULE, "2026-10", "2026-11")
    a = next(r for r in rows if r["client"] == "Issuer A")
    assert a["baseline_rate_bps"] == Decimal("175.00")
    assert a["rate_bps"] == Decimal("187.00")  # (4*2.05 + 6*1.75)/1000
    assert a["drift_bps"] == Decimal("12.00")
    assert a["flagged"] is True
    assert a["exceptions"] == 4 and a["exception_rate"] == 0.4
    b = next(r for r in rows if r["client"] == "Issuer B")
    assert b["flagged"] is False and b["drift_bps"] == Decimal("0.00")


def test_sql_kpis_reconcile_and_aggregate():
    rows = sql_kpis(_batch(), SCHEDULE)
    a_nov = next(r for r in rows if r["client"] == "Issuer A"
                 and r["month"] == "2026-11")
    assert a_nov["txns"] == 10
    assert a_nov["volume"] == Decimal("1000.00")
    assert a_nov["assessed"] == Decimal("18.70")
    assert a_nov["expected"] == Decimal("17.50")
    assert a_nov["variance"] == Decimal("1.20")


def test_remediation_queue_groups_and_ranks():
    txns = [txn("t1", "2.05"), txn("t2", "2.05"),
            txn("t3", "1.60", client="Issuer B")]
    queue = remediation_queue(check_assessments(txns, SCHEDULE))
    assert queue[0]["client"] == "Issuer A"
    assert queue[0]["items"] == 2
    assert queue[0]["net_variance"] == Decimal("0.60")
    assert queue[0]["direction"] == "credit_client"
    assert queue[1]["direction"] == "debit_client"
    assert queue[1]["net_variance"] == Decimal("-0.15")


def test_amount_outliers_median_mad():
    txns = [txn(f"t{i}", "1.75", amount=str(90 + i)) for i in range(20)]
    txns.append(txn("big", "175.00", amount="10000.00"))
    flagged = amount_outliers(txns)
    assert [f[0] for f in flagged] == ["big"]


def test_compliance_report_mentions_queue_and_drift():
    report = compliance_report(_batch(), SCHEDULE, "2026-10", "2026-11")
    assert "exceptions: 4" in report
    assert "rate_table_mismatch" in report
    assert "credit_client" in report
    assert "Issuer A / consumer_credit" in report


def test_empty_batch_report():
    assert "Transactions checked: 0" in compliance_report(
        [], SCHEDULE, "2026-10", "2026-11")
