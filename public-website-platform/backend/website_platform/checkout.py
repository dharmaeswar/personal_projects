"""Payments checkout + risk review model (Dec 11, 2026 update).

Added for the Stripe Frontend Engineer, Payments & Risk role (8289422):
the merchant checkout flow behind the React CheckoutForm — a payment
intent is validated, risk-scored (allow / review / deny with plain
reasons), and confirmed idempotently so a retried submit never charges
twice. Synthetic data only; no real payment is processed and no card
number is stored (only a synthetic token reference and last four).
"""
from __future__ import annotations

CURRENCIES = {"USD", "EUR", "GBP", "CAD"}
MAX_AMOUNT_CENTS = 10_000_000  # $100,000 synthetic cap


class CheckoutError(ValueError):
    pass


def risk_decision(amount_cents, *, attempts_last_hour=0, new_customer=False,
                  billing_country=None, ip_country=None):
    """Deterministic risk score 0-100 -> allow/review/deny with reasons."""
    score, reasons = 0, []
    if amount_cents >= 500_000:
        score += 40; reasons.append("large amount")
    elif amount_cents >= 100_000:
        score += 20; reasons.append("above-average amount")
    if attempts_last_hour >= 5:
        score += 35; reasons.append("high attempt velocity")
    elif attempts_last_hour >= 3:
        score += 15; reasons.append("elevated attempt velocity")
    if new_customer:
        score += 10; reasons.append("first payment for this customer")
    if billing_country and ip_country and billing_country != ip_country:
        score += 25; reasons.append("billing and IP country mismatch")
    decision = "deny" if score >= 70 else "review" if score >= 40 else "allow"
    return {"score": score, "decision": decision, "reasons": reasons}


class CheckoutService:
    """In-memory payment intents with idempotent confirmation."""

    def __init__(self):
        self._intents = {}
        self._by_key = {}
        self._seq = 0

    def create_intent(self, *, amount_cents, currency, merchant_id,
                      customer_id, idempotency_key, **risk_signals):
        if not isinstance(amount_cents, int) or isinstance(amount_cents, bool):
            raise CheckoutError("amount_cents must be integer cents")
        if amount_cents <= 0 or amount_cents > MAX_AMOUNT_CENTS:
            raise CheckoutError("amount_cents out of range")
        if currency not in CURRENCIES:
            raise CheckoutError(f"unsupported currency: {currency}")
        if not merchant_id or not customer_id or not idempotency_key:
            raise CheckoutError("merchant_id, customer_id, idempotency_key required")
        if idempotency_key in self._by_key:
            return self._by_key[idempotency_key]
        self._seq += 1
        intent = {
            "id": f"pi_{self._seq:04d}",
            "amount_cents": amount_cents, "currency": currency,
            "merchant_id": merchant_id, "customer_id": customer_id,
            "status": "requires_confirmation",
            "risk": risk_decision(amount_cents, **risk_signals),
        }
        self._intents[intent["id"]] = intent
        self._by_key[idempotency_key] = intent
        return intent

    def confirm(self, intent_id, *, payment_token, last4):
        intent = self._intents.get(intent_id)
        if intent is None:
            raise CheckoutError(f"unknown intent: {intent_id}")
        if intent["status"] in ("succeeded", "blocked"):
            return intent  # idempotent replay: never charge twice
        if not payment_token.startswith("tok_") or not (last4.isdigit() and len(last4) == 4):
            raise CheckoutError("payment_token must be a tok_ reference with last4")
        intent["payment"] = {"token": payment_token, "last4": last4}
        decision = intent["risk"]["decision"]
        intent["status"] = {"allow": "succeeded", "review": "in_review",
                            "deny": "blocked"}[decision]
        return intent
