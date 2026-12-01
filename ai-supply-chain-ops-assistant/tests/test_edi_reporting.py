"""Tests for ai_ops.edi_reporting: EDI 852/867 parsing, validation,
reconciliation against internal inventory, and supplier scorecards.
All data is synthetic and seeded in the module under test.
"""

from ai_ops.edi_reporting import (
    DEMO_852,
    DEMO_867,
    demo_report,
    parse_852,
    parse_867,
    reconcile_852,
    supplier_scorecard,
    validate_852,
)


def _tx_852(lines):
    return "~\n".join(lines) + "~"


def test_parse_852_demo_has_two_products():
    records = parse_852(DEMO_852)
    assert len(records) == 2
    assert records[0]["product"] == "MED-GLOVE-NIT-100"
    assert records[0]["supplier"] == "SUP-MEDLINE-01"
    assert records[0]["control_number"] == "0001"
    assert records[0]["report_date"] == "20261120"
    assert records[0]["qty_sold"] == 11200
    assert records[0]["qty_on_hand"] == 48000
    assert records[0]["dc"] == "DC-COLUMBUS"
    assert records[1]["product"] == "MED-GAUZE-4X4"
    assert records[1]["qty_sold"] == 6300


def test_parse_867_demo():
    records = parse_867(DEMO_867)
    assert len(records) == 1
    rec = records[0]
    assert rec["product"] == "MED-GLOVE-NIT-100"
    assert rec["supplier"] == "SUP-MEDLINE-01"
    assert rec["reseller"] == "RESELLER-HEALTH-77"
    assert rec["qty_transferred"] == 5000
    assert rec["qty_resold"] == 4800


def test_demo_transmissions_are_clean():
    report = demo_report()
    assert report["issues"] == []
    assert len(report["reconciliation"]) == 2
    assert all(not row["flagged"] for row in report["reconciliation"])
    assert len(report["scorecard"]) == 1
    card = report["scorecard"][0]
    assert card["supplier"] == "SUP-MEDLINE-01"
    assert card["units_sold"] == 11200 + 6300
    assert card["units_resold"] == 4800
    assert card["reported_on_hand"] == 48000 + 22000
    assert card["reconciliation_flags"] == 0


def test_validate_missing_quantities():
    records = parse_852(_tx_852([
        "ST*852*0009", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
    ]))
    codes = {i["code"] for i in validate_852(records)}
    assert "MISSING_QTY_SOLD" in codes
    assert "MISSING_QTY_ON_HAND" in codes


def test_validate_unknown_product():
    records = parse_852(_tx_852([
        "ST*852*0010", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-UNKNOWN-999*UP*000000000001", "DTM*DC-COLUMBUS",
        "QTY*QA*10", "QTY*QH*20",
    ]))
    codes = {i["code"] for i in validate_852(records)}
    assert "UNKNOWN_PRODUCT" in codes


def test_validate_negative_quantity():
    records = parse_852(_tx_852([
        "ST*852*0011", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*-5", "QTY*QH*100",
    ]))
    issues = validate_852(records)
    assert any(i["code"] == "NEGATIVE_QTY" for i in issues)


def test_validate_duplicate_control_number():
    records = parse_852(_tx_852([
        "ST*852*0012", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*10", "QTY*QH*20",
    ]) + _tx_852([
        "ST*852*0012", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-DALLAS",
        "QTY*QA*8", "QTY*QH*15",
    ]))
    issues = validate_852(records)
    assert any(i["code"] == "DUPLICATE_CONTROL" for i in issues)


def test_validate_unregistered_product_for_supplier():
    records = parse_852(_tx_852([
        "ST*852*0013", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-GLOVE-NIT-100*UP*012345678905", "DTM*DC-COLUMBUS",
        "QTY*QA*10", "QTY*QH*20",
    ]))
    issues = validate_852(records)
    assert any(i["code"] == "UNREGISTERED_PRODUCT" for i in issues)


def test_validate_stale_report():
    records = parse_852(_tx_852([
        "ST*852*0014", "N1*SU*SUP-BD-02", "BPT*00*20261001",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*10", "QTY*QH*20",
    ]))
    issues = validate_852(records, latest_report_date="20261120")
    assert any(i["code"] == "STALE_REPORT" for i in issues)


def test_validate_non_numeric_quantity_is_a_parse_issue():
    records = parse_852(_tx_852([
        "ST*852*0015", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*abc", "QTY*QH*20",
    ]))
    issues = validate_852(records)
    assert any(i["code"] == "PARSE" for i in issues)


def test_reconcile_flags_large_variance():
    records = parse_852(_tx_852([
        "ST*852*0016", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*400", "QTY*QH*5000",
    ]))
    rows = reconcile_852(records)
    assert len(rows) == 1
    assert rows[0]["internal_on_hand"] == 9500
    assert rows[0]["flagged"] is True
    assert rows[0]["variance"] < -0.4


def test_reconcile_small_variance_not_flagged():
    records = parse_852(_tx_852([
        "ST*852*0017", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*400", "QTY*QH*9400",
    ]))
    rows = reconcile_852(records)
    assert rows[0]["flagged"] is False
    assert abs(rows[0]["variance"]) < 0.02


def test_reconcile_unknown_dc_notes_instead_of_crashing():
    records = parse_852(_tx_852([
        "ST*852*0018", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-NOWHERE",
        "QTY*QA*400", "QTY*QH*100",
    ]))
    rows = reconcile_852(records)
    assert rows[0]["variance"] is None
    assert "no internal record" in rows[0]["note"]


def test_scorecard_weeks_of_supply():
    records_852 = parse_852(DEMO_852)
    records_867 = parse_867(DEMO_867)
    cards = supplier_scorecard(records_852, records_867)
    assert len(cards) == 1
    card = cards[0]
    # On hand 70,000; weekly demand for Medline products:
    # gloves (1600+1400) + gauze (900+750) = 4650/day -> 32,550/week.
    assert card["weeks_of_supply"] == round(70000 / 32550, 1)


def test_scorecard_counts_reconciliation_flags():
    records_852 = parse_852(_tx_852([
        "ST*852*0019", "N1*SU*SUP-BD-02", "BPT*00*20261120",
        "LIN*MED-SYRINGE-5ML*UP*012345678920", "DTM*DC-COLUMBUS",
        "QTY*QA*400", "QTY*QH*100",
    ]))
    cards = supplier_scorecard(records_852, [])
    assert cards[0]["reconciliation_flags"] == 1
    assert cards[0]["units_sold"] == 400
    assert cards[0]["units_resold"] == 0


def test_parse_867_non_numeric_quantity_is_parse_issue():
    records = parse_867(_tx_852([
        "ST*867*0020", "N1*SU*SUP-MEDLINE-01", "BPT*00*20261120",
        "LIN*MED-GLOVE-NIT-100*UP*012345678905",
        "N1*RE*RESELLER-HEALTH-77", "QTY*QT*xx", "QTY*QR*10",
    ]))
    assert records[0]["issues"], "expected a parse issue on the bad quantity"
    assert records[0]["qty_resold"] == 10
