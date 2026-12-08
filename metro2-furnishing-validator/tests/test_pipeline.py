from datetime import date

from metro2.data import build_dataset
from metro2.disputes import (close_dispute, dispute_summary, due_date,
                             new_dispute, overdue_disputes)
from metro2.parser import parse_file
from metro2.reconcile import reconcile
from metro2.report import defect_report, render_text_report
from metro2.rules import run_all


def test_reconcile_catches_all_four_variances():
    furnished_text, prior_text, servicing, _ = build_dataset()
    records, _ = parse_file(furnished_text)
    variances = reconcile(records, servicing)
    kinds = sorted(v["kind"] for v in variances)
    assert kinds == ["balance_variance", "dofd_variance",
                     "dofd_variance", "missing_from_file"]
    missing = [v for v in variances if v["kind"] == "missing_from_file"]
    assert missing[0]["account"] == "PL-1004"


def test_reconcile_clean_when_everything_matches():
    furnished_text, _, servicing, _ = build_dataset()
    records, _ = parse_file(furnished_text)
    clean_servicing = [
        {**row, "balance": 3200}
        if row["account_number"] == "CC-4004" else row
        for row in servicing
    ]
    clean_servicing = [
        {**row, "date_of_first_delinquency": ""}
        if row["account_number"] == "PL-1003" else row
        for row in clean_servicing
    ]
    clean_servicing = [
        {**row, "date_of_first_delinquency": "12022026"}
        if row["account_number"] == "HL-3002" else row
        for row in clean_servicing
    ]
    clean_servicing = [row for row in clean_servicing
                       if row["account_number"] != "PL-1004"]
    assert reconcile(records, clean_servicing) == []


def test_dispute_due_date_is_30_days_after_receipt():
    assert due_date(date(2026, 11, 1)) == date(2026, 12, 1)


def test_overdue_dispute_flagged_and_closed_one_not():
    _, _, _, disputes = build_dataset()
    overdue = overdue_disputes(disputes, date(2026, 12, 8))
    assert [d["dispute_id"] for d in overdue] == ["ACDV-501"]


def test_dispute_summary_counts():
    _, _, _, disputes = build_dataset()
    summary = dispute_summary(disputes, date(2026, 12, 8))
    assert summary == {
        "total": 2, "open": 1, "closed": 1, "overdue": 1,
        "by_type": {"ACDV": 1, "AUD": 1},
        "overdue_list": [d for d in disputes
                         if d["dispute_id"] == "ACDV-501"],
    }


def test_close_dispute_records_correction():
    dispute = new_dispute("ACDV-999", "ACDV", "PL-1001",
                          date(2026, 11, 15), "current_balance")
    closed = close_dispute(dispute, "balance corrected",
                           date(2026, 12, 1))
    assert closed["status"] == "closed"
    assert closed["correction"] == "balance corrected"
    assert dispute["status"] == "open"


def test_defect_report_sizes_the_problem():
    furnished_text, prior_text, servicing, disputes = build_dataset()
    records, _ = parse_file(furnished_text)
    prior_records, _ = parse_file(prior_text)
    report = defect_report(run_all(records, prior_records), len(records))
    assert report["records_checked"] == 12
    assert report["rules_run"] == 168
    assert report["defects"] == 7
    assert report["blocking"] == 5
    assert report["warnings"] == 2
    assert report["accounts_affected"] == 7
    assert abs(report["share_affected"] - 7 / 12) < 1e-9


def test_rendered_report_names_each_defect():
    furnished_text, prior_text, servicing, disputes = build_dataset()
    records, _ = parse_file(furnished_text)
    prior_records, _ = parse_file(prior_text)
    report = defect_report(run_all(records, prior_records), len(records))
    text = render_text_report(
        report, reconcile(records, servicing),
        dispute_summary(disputes, date(2026, 12, 8)), [])
    for acct in ["PL-1003", "SL-2002", "HL-3001", "HL-3002", "CC-4002",
                 "CC-4003", "PL-1005", "PL-1004", "CC-4004"]:
        assert acct in text
    assert "OVERDUE ACDV-501" in text
