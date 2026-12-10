"""Tests for paymsg.rails — cross-border routing, local IDs, FX, value dates.

All identifiers are synthetic examples chosen to pass/fail the real
checksum algorithms; no real account is referenced.
"""

import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paymsg.parse import Message  # noqa: E402
from paymsg.rails import (  # noqa: E402
    aba_routing_ok,
    add_business_days,
    clabe_ok,
    convert_fx,
    pick_rail,
    route_payment,
    sort_code_ok,
    wallet_ok,
)

VALID_IBAN = "DE89370400440532013000"
VALID_CLABE = "002010077777777771"
WALLET = "0x" + "ab" * 20
MONDAY_10AM = datetime(2026, 12, 7, 10, 0)   # 2026-12-07 is a Monday
FRIDAY_6PM = datetime(2026, 12, 11, 18, 0)   # after the SEPA cut-off


def msg(currency="EUR", amount="1000.00", iban=VALID_IBAN):
    return Message(msg_id="T-1", currency=currency,
                   amount=Decimal(amount), creditor_iban=iban)


# --- local identifier checks -------------------------------------------------

def test_clabe_checksum():
    assert clabe_ok(VALID_CLABE)
    assert not clabe_ok(VALID_CLABE[:-1] + "2")
    assert not clabe_ok("00201007777777777")       # 17 digits
    assert not clabe_ok("00201007777777777A")


def test_sort_code_and_account():
    assert sort_code_ok("20-00-00", "12345678")
    assert sort_code_ok("200000")
    assert not sort_code_ok("20-00-0")
    assert not sort_code_ok("20-00-00", "1234567")


def test_aba_routing_checksum():
    assert aba_routing_ok("021000021")
    assert not aba_routing_ok("021000022")
    assert not aba_routing_ok("02100002")


def test_wallet_shape():
    assert wallet_ok(WALLET)
    assert not wallet_ok("ab" * 20)
    assert not wallet_ok("0x1234")


# --- FX ----------------------------------------------------------------------

def test_fx_applies_spread_and_rounds_to_minor_unit():
    quote = convert_fx(Decimal("1000"), "USD", "EUR",
                       {("USD", "EUR"): Decimal("0.92")}, spread_bps=25)
    assert quote.converted_amount == Decimal("917.70")
    assert quote.applied_rate < quote.mid_rate


def test_fx_inverse_rate_and_zero_decimal_currency():
    quote = convert_fx(Decimal("100"), "USD", "JPY",
                       {("JPY", "USD"): Decimal("0.0067")}, spread_bps=0)
    assert quote.converted_amount == quote.converted_amount.to_integral_value()
    assert quote.converted_amount > Decimal("14000")


def test_fx_missing_rate_raises_never_defaults():
    with pytest.raises(KeyError):
        convert_fx(Decimal("10"), "USD", "MXN", {})


# --- value dates -------------------------------------------------------------

def test_business_day_rolls_over_weekend():
    assert add_business_days(date(2026, 12, 11), 1) == date(2026, 12, 14)
    assert add_business_days(date(2026, 12, 12), 0) == date(2026, 12, 14)


# --- routing -----------------------------------------------------------------

def test_pick_rail_local_vs_fallback():
    assert pick_rail("DE", "EUR").name == "SEPA"
    assert pick_rail("GB", "GBP").name == "Faster Payments"
    assert pick_rail("MX", "MXN").name == "SPEI"
    assert pick_rail("US", "USD").name == "ACH"
    assert pick_rail("JP", "JPY").name.startswith("Correspondent")
    assert pick_rail("DE", "USD").name.startswith("Correspondent")


def test_sepa_route_accepted_with_value_date_and_fee():
    decision = route_payment(msg(), "DE", submitted_at=MONDAY_10AM)
    assert decision.accepted and decision.rail == "SEPA"
    assert decision.value_date == "2026-12-08"      # T+1 business day
    assert decision.fee == Decimal("0.50")          # 5bps of 1000


def test_after_cutoff_rolls_acceptance_over_weekend():
    decision = route_payment(msg(), "DE", submitted_at=FRIDAY_6PM)
    assert decision.accepted
    assert decision.value_date == "2026-12-15"      # Mon acceptance + T+1
    assert any("cut-off" in r for r in decision.reasons)


def test_sepa_without_iban_rejected():
    decision = route_payment(msg(iban=""), "FR", submitted_at=MONDAY_10AM)
    assert not decision.accepted
    assert any("IBAN" in e for e in decision.errors)


def test_spei_route_checks_clabe():
    ok = route_payment(msg(currency="MXN", iban=""), "MX",
                       local_id=VALID_CLABE, submitted_at=MONDAY_10AM)
    assert ok.accepted and ok.rail == "SPEI"
    assert ok.value_date == "2026-12-07"            # same-day rail
    bad = route_payment(msg(currency="MXN", iban=""), "MX",
                        local_id="002010077777777772",
                        submitted_at=MONDAY_10AM)
    assert not bad.accepted


def test_faster_payments_needs_sort_code_and_account():
    decision = route_payment(msg(currency="GBP", iban=""), "GB",
                             local_id="20-00-00/12345678",
                             submitted_at=MONDAY_10AM)
    assert decision.accepted and decision.rail == "Faster Payments"
    missing = route_payment(msg(currency="GBP", iban=""), "GB",
                            submitted_at=MONDAY_10AM)
    assert not missing.accepted


def test_cross_currency_route_converts_then_routes_locally():
    decision = route_payment(
        msg(currency="USD", iban=""), "MX", payout_currency="MXN",
        local_id=VALID_CLABE,
        fx_rates={("USD", "MXN"): Decimal("17.10")},
        submitted_at=MONDAY_10AM)
    assert decision.accepted and decision.rail == "SPEI"
    assert decision.fx is not None
    assert decision.fx.converted_amount == Decimal("17057.25")


def test_cross_currency_without_rate_rejected_not_guessed():
    decision = route_payment(msg(currency="USD", iban=""), "MX",
                             payout_currency="MXN", local_id=VALID_CLABE,
                             submitted_at=MONDAY_10AM)
    assert not decision.accepted
    assert any("no FX rate" in e for e in decision.errors)


def test_stablecoin_corridor_when_preferred():
    decision = route_payment(msg(currency="USD", iban=""), "SG",
                             local_id=WALLET, prefer_stablecoin=True,
                             submitted_at=MONDAY_10AM)
    assert decision.accepted and decision.rail == "Stablecoin corridor"
    bad = route_payment(msg(currency="USD", iban=""), "SG",
                        local_id="not-a-wallet", prefer_stablecoin=True,
                        submitted_at=MONDAY_10AM)
    assert not bad.accepted


def test_non_positive_amount_rejected():
    decision = route_payment(msg(amount="0"), "DE", submitted_at=MONDAY_10AM)
    assert not decision.accepted
