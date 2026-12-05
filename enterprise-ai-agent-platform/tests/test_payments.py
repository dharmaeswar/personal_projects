"""Tests for the payments agent pack (Worldpay update, Dec 2026)."""
from datetime import date

import pytest

from agent_platform.payments import (
    answer_merchant_question,
    flag_anomalies,
    lookup_transaction,
    merchant_median_amount,
    settlement_date,
)
from agent_platform.tools import AuthorizationError, ToolRegistry


def payments_tools():
    tools = ToolRegistry()
    tools.register_payments_tools()
    return tools


def test_amount_outlier_flagged():
    flagged = {f["txn_id"]: f["reasons"] for f in flag_anomalies()}
    assert "TXN-1004" in flagged  # $480 vs MERCH-01 median $51.88
    assert any("3x the merchant median" in r for r in flagged["TXN-1004"])


def test_velocity_burst_flagged():
    flagged = {f["txn_id"]: f["reasons"] for f in flag_anomalies()}
    for txn_id in ("TXN-1011", "TXN-1012", "TXN-1013",
                   "TXN-1014", "TXN-1015", "TXN-1016"):
        assert txn_id in flagged  # 6 MERCH-03 transactions in hour 14
        assert any("velocity burst" in r for r in flagged[txn_id])


def test_cross_border_high_value_flagged():
    flagged = {f["txn_id"]: f["reasons"] for f in flag_anomalies()}
    assert "TXN-1007" in flagged  # CA card, US merchant, $310
    assert any("cross-border" in r for r in flagged["TXN-1007"])


def test_clean_transactions_not_flagged():
    flagged = {f["txn_id"] for f in flag_anomalies()}
    for txn_id in ("TXN-1001", "TXN-1002", "TXN-1003",
                   "TXN-1005", "TXN-1006"):
        assert txn_id not in flagged


def test_flag_count_is_eight():
    assert len(flag_anomalies()) == 8  # 1 outlier + 1 cross-border + 6 velocity


def test_merchant_median_amount():
    assert merchant_median_amount("MERCH-01") == pytest.approx(51.875)
    assert merchant_median_amount("MERCH-03") == pytest.approx(18.975)
    with pytest.raises(ValueError):
        merchant_median_amount("MERCH-99")


def test_settlement_date_skips_weekend():
    assert settlement_date(date(2026, 12, 4)) == date(2026, 12, 7)  # Fri -> Mon
    assert settlement_date(date(2026, 12, 7)) == date(2026, 12, 8)  # Mon -> Tue


def test_lookup_transaction_round_trip():
    txn = lookup_transaction("txn-1004")
    assert txn is not None and txn["amount"] == 480.00
    assert lookup_transaction("TXN-9999") is None


def test_merchant_question_cites_chargeback_policy():
    result = answer_merchant_question(
        "How long does a customer have to dispute a chargeback?")
    assert "PAY-001" in result["citations"]
    assert "120 days" in result["answer"]


def test_merchant_question_with_transaction_id():
    result = answer_merchant_question(
        "When does TXN-1001 settle?")
    assert "TXN-1001" in result["answer"]
    assert "$42.50" in result["answer"]


def test_merchant_question_with_no_match_says_so():
    result = answer_merchant_question("What is the weather on Mars?")
    assert result["citations"] == []
    assert "No payments policy passage" in result["answer"]


def test_payments_tools_denied_without_scope():
    tools = payments_tools()
    with pytest.raises(AuthorizationError):
        tools.call("lookup_transaction", ["docs:read"], txn_id="TXN-1001")


def test_payments_tools_allowed_and_audited():
    tools = payments_tools()
    out = tools.call("lookup_transaction", ["payments:read"], txn_id="TXN-1001")
    assert "$42.50" in out
    assert tools.audit_log[-1]["tool"] == "lookup_transaction"
    assert tools.audit_log[-1]["allowed"] == "True"


def test_flag_anomalies_tool_output():
    tools = payments_tools()
    out = tools.call("flag_anomalies", ["payments:read"])
    assert "8 anomalous transaction(s)" in out
    assert "TXN-1004" in out


def test_settlement_status_tool_uses_seeded_date():
    tools = payments_tools()
    out = tools.call("settlement_status", ["payments:read"], txn_id="TXN-1001")
    assert "2026-12-04" in out and "2026-12-07" in out  # Fri -> Mon
    assert tools.call("settlement_status", ["payments:read"],
                      txn_id="TXN-9999") == "No transaction found for TXN-9999."
