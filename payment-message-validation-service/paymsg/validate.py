"""Field-level validation for parsed payment messages.

Checks: IBAN checksum (ISO 13616 mod-97), BIC format (ISO 9362),
ISO 4217 currency code, positive Decimal amount, ISO value date,
presence of the mandatory fields, and duplicate message ids within
a file. Every failure is a plain-language error string; nothing here
claims a message is valid for a real payment network.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .parse import Message

# The currency codes the synthetic samples use; extend as needed.
ISO_4217 = {
    "USD", "EUR", "GBP", "CHF", "JPY", "CAD", "AUD", "SEK", "NOK",
    "DKK", "NZD", "SGD", "HKD", "PLN", "CZK", "HUF", "MXN", "ZAR",
    "INR", "KRW", "BRL",
}

BIC_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
IBAN_RE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")


@dataclass
class ValidationError:
    msg_id: str
    field: str
    detail: str

    def __str__(self) -> str:
        return f"{self.msg_id or '?'}: {self.field}: {self.detail}"


def iban_checksum_ok(iban: str) -> bool:
    """ISO 13616 mod-97 check: rearranged IBAN must be congruent to 1."""
    if not IBAN_RE.match(iban or ""):
        return False
    rearranged = (iban[4:] + iban[:4]).upper()
    numeric = "".join(str(int(ch, 36)) if ch.isalpha() else ch for ch in rearranged)
    return int(numeric) % 97 == 1


def bic_ok(bic: str) -> bool:
    return bool(BIC_RE.match((bic or "").strip().upper()))


def validate_message(msg: Message, seen_ids: set | None = None) -> list[ValidationError]:
    """Validate one message; returns a (possibly empty) error list."""
    errors: list[ValidationError] = []
    mid = msg.msg_id or "?"

    for err in msg.parse_errors:
        errors.append(ValidationError(mid, "parse", err))

    if not msg.msg_id:
        errors.append(ValidationError(mid, "msg_id", "missing message reference"))
    elif seen_ids is not None:
        if msg.msg_id in seen_ids:
            errors.append(ValidationError(mid, "msg_id", "duplicate message id in this file"))
        else:
            seen_ids.add(msg.msg_id)

    if not msg.value_date:
        errors.append(ValidationError(mid, "value_date", "missing value date"))
    else:
        try:
            y, m, d = (int(p) for p in msg.value_date.split("-"))
            date(y, m, d)
        except (ValueError, TypeError):
            errors.append(ValidationError(mid, "value_date", f"not a real date: {msg.value_date!r}"))

    if msg.currency not in ISO_4217:
        errors.append(ValidationError(mid, "currency", f"not an ISO 4217 code: {msg.currency!r}"))
    if msg.amount is None:
        errors.append(ValidationError(mid, "amount", "missing amount"))
    elif not isinstance(msg.amount, Decimal) or msg.amount <= 0:
        errors.append(ValidationError(mid, "amount", f"amount must be a positive number, got {msg.amount!r}"))

    if not msg.debtor_iban:
        errors.append(ValidationError(mid, "debtor_iban", "missing debtor IBAN"))
    elif not iban_checksum_ok(msg.debtor_iban):
        errors.append(ValidationError(mid, "debtor_iban", f"IBAN fails mod-97 check: {msg.debtor_iban}"))
    if not msg.creditor_iban:
        errors.append(ValidationError(mid, "creditor_iban", "missing creditor IBAN"))
    elif not iban_checksum_ok(msg.creditor_iban):
        errors.append(ValidationError(mid, "creditor_iban", f"IBAN fails mod-97 check: {msg.creditor_iban}"))

    for field_name in ("debtor_bic", "creditor_bic"):
        bic = getattr(msg, field_name)
        if bic and not bic_ok(bic):
            errors.append(ValidationError(mid, field_name, f"not a valid BIC: {bic!r}"))

    if not msg.creditor_name:
        errors.append(ValidationError(mid, "creditor_name", "missing creditor name"))
    return errors


def validate_all(messages: list[Message]) -> list[ValidationError]:
    """Validate a whole file, tracking duplicate ids across messages."""
    seen: set = set()
    errors: list[ValidationError] = []
    for msg in messages:
        errors.extend(validate_message(msg, seen))
    return errors
