"""Cross-border rail routing, local-identifier checks, and FX conversion.

Added Dec 10, 2026 for the Ramp Software Engineer, International role
(Ashby be75224c): the layer that decides *how* a validated payment
instruction would travel — which local rail fits the creditor's country
and currency (SEPA, UK Faster Payments, Mexico SPEI, US ACH), when a
correspondent-bank fallback or a stablecoin corridor is the shape that
fits, what local identifier that rail demands (IBAN, sort code, CLABE,
ABA routing number), whether the instruction is inside the rail's
cut-off, what value date settlement lands on, and what an FX conversion
into the payout currency costs after spread.

Everything here is a local, synthetic model of those decisions. No rail
is contacted, no bank or stablecoin network is reached, and no real
payment is sent. Rail rules are simplified shapes for engineering
practice, not a compliance source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

# SEPA-area creditor countries (simplified shape, EUR payouts).
SEPA_COUNTRIES = {
    "AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE",
    "IT", "LT", "LU", "LV", "MT", "NL", "PT", "SI", "SK",
}

# ISO 4217 minor units for the currencies this module converts.
MINOR_UNITS = {"JPY": 0, "KRW": 0, "KWD": 3, "BHD": 3}
DEFAULT_MINOR_UNITS = 2


@dataclass(frozen=True)
class Rail:
    """One payment rail's simplified operating shape."""

    name: str
    currency: str            # payout currency the rail settles in
    countries: frozenset     # creditor countries it serves locally
    local_id: str            # identifier it demands: iban/sort_code/clabe/routing/wallet
    cutoff: time             # same-day cut-off, creditor-local shape
    settlement_days: int     # business days from acceptance to value
    fee_bps: int             # illustrative fee, basis points of amount


RAILS = (
    Rail("SEPA", "EUR", frozenset(SEPA_COUNTRIES), "iban",
         time(16, 0), 1, 5),
    Rail("Faster Payments", "GBP", frozenset({"GB"}), "sort_code",
         time(23, 59), 0, 8),
    Rail("SPEI", "MXN", frozenset({"MX"}), "clabe",
         time(18, 0), 0, 10),
    Rail("ACH", "USD", frozenset({"US"}), "routing",
         time(17, 0), 1, 4),
)
CORRESPONDENT = Rail("Correspondent (SWIFT shape)", "", frozenset(),
                     "iban", time(15, 0), 2, 45)
STABLECOIN = Rail("Stablecoin corridor", "USD", frozenset(),
                  "wallet", time(23, 59), 0, 15)


# ---------------------------------------------------------------------------
# Local identifier checks (real checksum algorithms, synthetic inputs)
# ---------------------------------------------------------------------------

def clabe_ok(clabe: str) -> bool:
    """Mexican CLABE: 18 digits, weighted 3-7-1 checksum over first 17."""
    digits = re.sub(r"\s", "", clabe or "")
    if not re.fullmatch(r"\d{18}", digits):
        return False
    weights = (3, 7, 1)
    total = sum((int(d) * weights[i % 3]) % 10 for i, d in enumerate(digits[:17]))
    return (10 - total % 10) % 10 == int(digits[17])


def sort_code_ok(sort_code: str, account: str = "") -> bool:
    """UK sort code: 6 digits (NN-NN-NN); account, when given, 8 digits."""
    code = re.sub(r"[-\s]", "", sort_code or "")
    if not re.fullmatch(r"\d{6}", code):
        return False
    return not account or bool(re.fullmatch(r"\d{8}", re.sub(r"\s", "", account)))


def aba_routing_ok(routing: str) -> bool:
    """US ABA routing number: 9 digits, 3-7-1 weighted checksum mod 10."""
    digits = re.sub(r"\s", "", routing or "")
    if not re.fullmatch(r"\d{9}", digits):
        return False
    weights = (3, 7, 1, 3, 7, 1, 3, 7, 1)
    return sum(int(d) * w for d, w in zip(digits, weights)) % 10 == 0


def wallet_ok(address: str) -> bool:
    """Stablecoin wallet shape: 0x + 40 hex chars (EVM-style)."""
    return bool(re.fullmatch(r"0x[0-9a-fA-F]{40}", (address or "").strip()))


LOCAL_ID_CHECKS = {
    "clabe": lambda v: clabe_ok(v),
    "sort_code": lambda v: sort_code_ok(v.split("/")[0],
                                        v.split("/")[1] if "/" in v else ""),
    "routing": aba_routing_ok,
    "wallet": wallet_ok,
}


# ---------------------------------------------------------------------------
# FX conversion
# ---------------------------------------------------------------------------

def minor_unit_quantum(currency: str) -> Decimal:
    places = MINOR_UNITS.get(currency.upper(), DEFAULT_MINOR_UNITS)
    return Decimal(1).scaleb(-places)


@dataclass
class FxQuote:
    from_currency: str
    to_currency: str
    mid_rate: Decimal
    spread_bps: int
    applied_rate: Decimal
    source_amount: Decimal
    converted_amount: Decimal   # rounded to the payout currency's minor unit


def convert_fx(amount: Decimal, from_currency: str, to_currency: str,
               rates: dict, spread_bps: int = 25) -> FxQuote:
    """Convert with a spread taken off the mid rate.

    ``rates`` maps (from, to) tuples to Decimal mid rates; the inverse
    pair is derived when only it is present. Raises KeyError when no
    rate path exists — a missing rate must never silently become 1.0.
    """
    src, dst = from_currency.upper(), to_currency.upper()
    if src == dst:
        mid = Decimal(1)
    elif (src, dst) in rates:
        mid = Decimal(str(rates[(src, dst)]))
    elif (dst, src) in rates:
        mid = Decimal(1) / Decimal(str(rates[(dst, src)]))
    else:
        raise KeyError(f"no FX rate for {src}->{dst}")
    applied = mid * (Decimal(1) - Decimal(spread_bps) / Decimal(10_000))
    converted = (amount * applied).quantize(
        minor_unit_quantum(dst), rounding=ROUND_HALF_UP)
    return FxQuote(src, dst, mid, spread_bps, applied, amount, converted)


# ---------------------------------------------------------------------------
# Value-date logic
# ---------------------------------------------------------------------------

def next_business_day(day: date) -> date:
    while day.weekday() >= 5:  # Saturday / Sunday shape; no holiday calendar
        day += timedelta(days=1)
    return day


def add_business_days(day: date, count: int) -> date:
    current = next_business_day(day)
    for _ in range(count):
        current = next_business_day(current + timedelta(days=1))
    return current


# ---------------------------------------------------------------------------
# Routing decision
# ---------------------------------------------------------------------------

@dataclass
class RouteDecision:
    rail: str
    payout_currency: str
    accepted: bool
    value_date: str = ""                 # ISO date settlement lands on
    fee: Decimal | None = None           # in payout currency
    fx: FxQuote | None = None
    reasons: list = field(default_factory=list)
    errors: list = field(default_factory=list)


def pick_rail(creditor_country: str, payout_currency: str,
              prefer_stablecoin: bool = False) -> Rail:
    """Local rail when country+currency match one; else the fallback shape."""
    country, currency = creditor_country.upper(), payout_currency.upper()
    if prefer_stablecoin and currency == STABLECOIN.currency:
        return STABLECOIN
    for rail in RAILS:
        if country in rail.countries and currency == rail.currency:
            return rail
    return CORRESPONDENT


def route_payment(message, creditor_country: str, payout_currency: str = "",
                  local_id: str = "", fx_rates: dict | None = None,
                  spread_bps: int = 25, submitted_at: datetime | None = None,
                  prefer_stablecoin: bool = False) -> RouteDecision:
    """Decide how one validated Message would travel to its creditor.

    ``message`` is a paymsg.parse.Message (amount + currency already
    validated). ``local_id`` is the rail-specific identifier the
    creditor supplied (IBAN comes from the message itself; sort code
    as ``NN-NN-NN/account``, CLABE, ABA routing, or wallet address).
    """
    currency = (payout_currency or message.currency or "").upper()
    rail = pick_rail(creditor_country, currency, prefer_stablecoin)
    decision = RouteDecision(rail=rail.name, payout_currency=currency,
                             accepted=True)
    decision.reasons.append(
        f"{creditor_country.upper()}/{currency} routes via {rail.name}")

    # Local identifier the rail demands.
    if rail.local_id == "iban":
        if not message.creditor_iban:
            decision.errors.append(f"{rail.name} requires a creditor IBAN")
    else:
        check = LOCAL_ID_CHECKS[rail.local_id]
        if not local_id:
            decision.errors.append(
                f"{rail.name} requires a creditor {rail.local_id}")
        elif not check(local_id):
            decision.errors.append(
                f"creditor {rail.local_id} fails its format/checksum check")

    # Amount sanity before any money maths.
    if message.amount is None or message.amount <= 0:
        decision.errors.append("amount must be a positive Decimal")

    # FX into the payout currency when it differs from the source.
    payout_amount = message.amount
    if not decision.errors and currency != (message.currency or "").upper():
        try:
            decision.fx = convert_fx(message.amount, message.currency,
                                     currency, fx_rates or {}, spread_bps)
            payout_amount = decision.fx.converted_amount
            decision.reasons.append(
                f"FX {message.currency}->{currency} at "
                f"{decision.fx.applied_rate:.6f} after {spread_bps}bps spread")
        except KeyError as exc:
            decision.errors.append(str(exc))

    if decision.errors:
        decision.accepted = False
        return decision

    # Cut-off + settlement lag -> value date.
    submitted = submitted_at or datetime.now()
    start = submitted.date()
    if submitted.time() > rail.cutoff:
        start = add_business_days(start, 1)
        decision.reasons.append(
            f"submitted after the {rail.cutoff:%H:%M} cut-off; "
            "acceptance rolls to the next business day")
    decision.value_date = add_business_days(
        start, rail.settlement_days).isoformat()
    decision.fee = (payout_amount * Decimal(rail.fee_bps)
                    / Decimal(10_000)).quantize(
                        minor_unit_quantum(currency), rounding=ROUND_HALF_UP)
    return decision
