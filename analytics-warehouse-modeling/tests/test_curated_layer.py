from src.curated_layer import CURATED_MART_SQL, curate, homogenize, monthly_mart

RECORDS = [
    {"acct": "A1", "lob": "Auto", "bal": 100.005, "dt": "2026-11-30"},
    {"accountId": "A2", "businessLine": "Deposits", "currentBalance": 250.0,
     "snapshotDate": "2026-11-30"},
    {"acct": "A3", "lob": "auto", "bal": 50.0, "dt": "2026-11-30"},
    {"acct": "", "lob": "auto", "bal": 10.0, "dt": "2026-11-30"},
    {"accountId": "A4", "businessLine": "", "currentBalance": -5,
     "snapshotDate": "2026-11-30"},
    {"acct": "A1", "lob": "auto", "bal": 100.0, "dt": "2026-11-30"},
    {"acct": "A5", "lob": "cards", "bal": None, "dt": None},
]


def test_homogenize_both_shapes():
    rows = homogenize(RECORDS[:2])
    assert rows[0]["account_id"] == "A1"
    assert rows[0]["line_of_business"] == "auto"
    assert rows[1]["account_id"] == "A2"
    assert rows[1]["balance"] == 250.0


def test_curate_splits_good_and_quarantine():
    result = curate(RECORDS)
    assert len(result.rows) == 3
    assert len(result.quarantine) == 4


def test_quarantine_reasons_named():
    result = curate(RECORDS)
    reasons = {tuple(q["reasons"]) for q in result.quarantine}
    assert ("missing_account_id",) in reasons
    assert ("duplicate_account_snapshot",) in reasons
    assert ("missing_balance", "missing_as_of") in reasons


def test_balance_rounded():
    result = curate(RECORDS)
    a1 = [r for r in result.rows if r["account_id"] == "A1"][0]
    assert a1["balance"] == 100.0 or a1["balance"] == 100.01


def test_quality_score():
    result = curate(RECORDS)
    assert result.quality_score == round(3 / 7, 4)
    assert curate([]).quality_score == 1.0


def test_monthly_mart_aggregates():
    mart = monthly_mart(curate(RECORDS).rows)
    auto = [m for m in mart if m["line_of_business"] == "auto"][0]
    assert auto["month"] == "2026-11"
    assert auto["accounts"] == 2
    deposits = [m for m in mart if m["line_of_business"] == "deposits"][0]
    assert deposits["total_balance"] == 250.0


def test_mart_sql_is_warehouse_ansi():
    assert "curated_lob_monthly" in CURATED_MART_SQL
    assert "GROUP BY" in CURATED_MART_SQL
