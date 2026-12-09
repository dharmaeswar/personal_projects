"""Tests for the payment-message validation and reconciliation service."""

from decimal import Decimal

import pytest

from paymsg import (
    Message,
    LedgerRow,
    build_report,
    iban_checksum_ok,
    parse_mt_style,
    parse_pain001,
    reconcile,
    validate_all,
    validate_message,
)
from paymsg.reconcile import control_sum
from paymsg.validate import bic_ok


def _valid_msg(**overrides):
    base = dict(
        msg_id="TX-1",
        source_format="pain001",
        value_date="2026-11-27",
        currency="USD",
        amount=Decimal("100.00"),
        debtor_iban="GB29NWBK60161331926819",
        debtor_bic="NWBKGB2L",
        creditor_iban="DE89370400440532013000",
        creditor_bic="DEUTDEFF",
        creditor_name="Beta Supplies GmbH",
        remittance="Invoice 1",
    )
    base.update(overrides)
    return Message(**base)


# --- IBAN / BIC -----------------------------------------------------------

def test_iban_checksum_valid_known_ibans():
    assert iban_checksum_ok("GB29NWBK60161331926819")
    assert iban_checksum_ok("DE89370400440532013000")
    assert iban_checksum_ok("FR1420041010050500013M02606")


def test_iban_checksum_rejects_one_digit_change():
    assert not iban_checksum_ok("DE89370400440532013001")
    assert not iban_checksum_ok("GB29NWBK60161331926818")


def test_iban_checksum_rejects_bad_format():
    assert not iban_checksum_ok("DE89")
    assert not iban_checksum_ok("not-an-iban")
    assert not iban_checksum_ok("")


def test_bic_format():
    assert bic_ok("DEUTDEFF")
    assert bic_ok("NWBKGB2LXXX")  # 11-char BIC is fine
    assert bic_ok("deutdeff")  # case is normalised before matching
    assert not bic_ok("DEUT")
    assert not bic_ok("DEUTDEFF1!")


# --- pain.001 parsing ------------------------------------------------------

def test_parse_pain001_fields():
    xml = open("data/sample_messages.xml").read()
    msgs = parse_pain001(xml)
    assert len(msgs) == 3
    first = msgs[0]
    assert first.msg_id == "TX-1001"
    assert first.currency == "USD"
    assert first.amount == Decimal("1250.00")
    assert first.value_date == "2026-11-27"
    assert first.debtor_iban == "GB29NWBK60161331926819"
    assert first.creditor_iban == "DE89370400440532013000"
    assert first.creditor_name == "Beta Supplies GmbH"
    assert first.creditor_bic == "DEUTDEFF"
    assert first.debtor_bic == "NWBKGB2L"


def test_parse_pain001_bad_xml_reports_error():
    msgs = parse_pain001("<Document><unclosed>")
    assert len(msgs) == 1
    assert msgs[0].parse_errors


def test_parse_pain001_no_transactions_reports_error():
    msgs = parse_pain001("<Document></Document>")
    assert msgs[0].parse_errors


# --- MT-style parsing ------------------------------------------------------

def test_parse_mt_style_fields():
    text = open("data/sample_messages.mt.txt").read()
    msgs = parse_mt_style(text)
    assert len(msgs) == 2
    first = msgs[0]
    assert first.msg_id == "TX-2001"
    assert first.value_date == "2026-11-27"
    assert first.currency == "USD"
    assert first.amount == Decimal("750.00")
    assert first.debtor_iban == "GB29NWBK60161331926819"
    assert first.creditor_iban == "DE89370400440532013000"
    assert first.creditor_name == "Beta Supplies GmbH"
    assert first.remittance == "Invoice 9001"


def test_parse_mt_style_bad_32a_reports_error():
    msgs = parse_mt_style(":20:TX-9\n:32A:garbage\n")
    assert msgs[0].parse_errors
    assert msgs[0].amount is None


# --- validation ------------------------------------------------------------

def test_valid_message_has_no_errors():
    assert validate_message(_valid_msg()) == []


def test_validation_flags_bad_iban_bad_currency_bad_amount():
    errs = validate_message(_valid_msg(
        creditor_iban="DE89370400440532013001", currency="XXX",
        amount=Decimal("-5")))
    fields = {e.field for e in errs}
    assert {"creditor_iban", "currency", "amount"} <= fields


def test_validation_flags_missing_fields_and_bad_date():
    errs = validate_message(_valid_msg(
        msg_id="", value_date="2026-02-30", creditor_name=""))
    fields = {e.field for e in errs}
    assert {"msg_id", "value_date", "creditor_name"} <= fields


def test_validation_flags_duplicate_ids():
    msgs = [_valid_msg(), _valid_msg()]
    errs = validate_all(msgs)
    assert any(e.field == "msg_id" and "duplicate" in e.detail for e in errs)


def test_sample_file_has_exactly_one_validation_error():
    xml = open("data/sample_messages.xml").read()
    mt = open("data/sample_messages.mt.txt").read()
    errs = validate_all(parse_pain001(xml) + parse_mt_style(mt))
    assert len(errs) == 1
    assert errs[0].msg_id == "TX-1003"
    assert errs[0].field == "creditor_iban"


# --- reconciliation --------------------------------------------------------

def _ledger():
    return [
        LedgerRow("TX-1", "USD", Decimal("100.00")),
        LedgerRow("TX-2", "EUR", Decimal("50.00")),
        LedgerRow("TX-3", "USD", Decimal("10.00")),
    ]


def test_reconcile_clean_match():
    rec = reconcile([_valid_msg()], [LedgerRow("TX-1", "USD", Decimal("100.00"))])
    assert len(rec.matched) == 1
    assert rec.break_count == 0
    assert rec.match_rate == 1.0


def test_reconcile_missing_in_ledger_and_file():
    rec = reconcile([_valid_msg()], _ledger())
    assert [m.msg_id for m in rec.missing_in_ledger] == []
    assert len(rec.matched) == 1
    assert {r.reference for r in rec.missing_in_file} == {"TX-2", "TX-3"}


def test_reconcile_amount_mismatch():
    rec = reconcile([_valid_msg()], [LedgerRow("TX-1", "USD", Decimal("99.00"))])
    assert len(rec.amount_mismatches) == 1
    assert len(rec.matched) == 0


def test_reconcile_duplicate_in_file():
    rec = reconcile([_valid_msg(), _valid_msg()],
                    [LedgerRow("TX-1", "USD", Decimal("100.00"))])
    assert len(rec.duplicates_in_file) == 1
    assert len(rec.matched) == 1


def test_control_sum_groups_by_currency():
    totals = control_sum([_valid_msg(), _valid_msg(currency="EUR", amount=Decimal("5"))])
    assert totals == {"USD": Decimal("100.00"), "EUR": Decimal("5")}


def test_sample_reconciliation_report():
    xml = open("data/sample_messages.xml").read()
    mt = open("data/sample_messages.mt.txt").read()
    msgs = parse_pain001(xml) + parse_mt_style(mt)
    import csv
    with open("data/sample_ledger.csv", newline="") as fh:
        ledger = [LedgerRow(r["reference"], r["currency"], Decimal(r["amount"]))
                  for r in csv.DictReader(fh)]
    rec = reconcile(msgs, ledger)
    report = build_report(rec, validate_all(msgs))
    assert report["messages"] == 5
    assert report["matched"] == 4
    assert report["amount_mismatches"] == 1
    assert report["missing_in_file"] == 1
    assert report["breaks"] == 2
    assert report["validation_errors"] == 1
    assert "TX-1003" in report["text"]
    assert "TX-9999" in report["text"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
