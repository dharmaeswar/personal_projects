"""Payments agent pack: merchant-support conversational AI, RAG over
payments policy, and deterministic pattern recognition over transactions.

Added Dec 2026 for the Worldpay (Global Payments) Senior Associate AI
Engineer role (Req R0077896): the posting's team builds digital agents,
conversational AI, intelligent automation and pattern recognition across
text, image, speech and structured data, plus GenAI/RAG and MLOps. This
pack puts a payments-flavoured agent on the same platform: a merchant
support agent that answers chargeback, settlement, refund and PCI
questions only from retrieved policy passages and transaction records,
and an anomaly detector that flags amount outliers, velocity bursts and
cross-border high-value transactions.

All merchants, transactions and policy text are synthetic and seeded.
No real merchant, cardholder or account data is used, and no live model
or payment API is called. The rule-based detector is a stand-in for a
trained model; a real model plugs into the same ``flag_anomalies``
interface.
"""
from __future__ import annotations

import re
import statistics
from datetime import date, timedelta

from .retrieval import RetrievalIndex

# Seeded payments policy passages (synthetic wording, not any real
# processor's policy text).
PAYMENTS_POLICY_DOCS = [
    ("PAY-001", "Chargeback window",
     "A cardholder may dispute a transaction within 120 days of the "
     "transaction date. The merchant must respond with evidence within "
     "10 business days of the dispute notice or the chargeback stands."),
    ("PAY-002", "Settlement timing",
     "Settled funds reach the merchant account on the next business day "
     "after the transaction date (T+1). Transactions on Friday settle on "
     "Monday; weekends and bank holidays do not count as business days."),
    ("PAY-003", "Refunds",
     "A full refund is available before a transaction settles. After "
     "settlement only a partial refund is possible, and the refund must "
     "reference the original transaction id."),
    ("PAY-004", "PCI scope and card data",
     "Card numbers must never be stored in plain text. Card data is "
     "tokenized at capture; only the last four digits and the token may "
     "be kept. Agents must never repeat a full card number."),
    ("PAY-005", "Dispute evidence",
     "Strong dispute evidence is a signed receipt, delivery proof, or a "
     "record that the cardholder used the service after purchase. A "
     "missing receipt is not evidence."),
]

# Seeded synthetic transactions. MERCH-01 is a small online shop
# (typical ticket $40-$60); MERCH-02 a mid-size retailer ($100-$150);
# MERCH-03 a food-delivery merchant (many small tickets).
TRANSACTIONS = [
    {"txn_id": "TXN-1001", "merchant": "MERCH-01", "amount": 42.50,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 10, "status": "settled", "date": date(2026, 12, 4)},
    {"txn_id": "TXN-1002", "merchant": "MERCH-01", "amount": 55.00,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 11, "status": "settled", "date": date(2026, 12, 4)},
    {"txn_id": "TXN-1003", "merchant": "MERCH-01", "amount": 48.75,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 12, "status": "settled", "date": date(2026, 12, 4)},
    {"txn_id": "TXN-1004", "merchant": "MERCH-01", "amount": 480.00,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 13, "status": "pending", "date": date(2026, 12, 4)},
    {"txn_id": "TXN-1005", "merchant": "MERCH-02", "amount": 120.00,
     "currency": "USD", "channel": "card-present", "country": "US",
     "card_country": "US", "hour": 9, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1006", "merchant": "MERCH-02", "amount": 135.50,
     "currency": "USD", "channel": "card-present", "country": "US",
     "card_country": "US", "hour": 10, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1007", "merchant": "MERCH-02", "amount": 310.00,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "CA", "hour": 11, "status": "pending", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1011", "merchant": "MERCH-03", "amount": 18.20,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 14, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1012", "merchant": "MERCH-03", "amount": 22.40,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 14, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1013", "merchant": "MERCH-03", "amount": 15.90,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 14, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1014", "merchant": "MERCH-03", "amount": 19.75,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 14, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1015", "merchant": "MERCH-03", "amount": 21.10,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 14, "status": "settled", "date": date(2026, 12, 7)},
    {"txn_id": "TXN-1016", "merchant": "MERCH-03", "amount": 17.60,
     "currency": "USD", "channel": "e-commerce", "country": "US",
     "card_country": "US", "hour": 14, "status": "settled", "date": date(2026, 12, 7)},
]

AMOUNT_OUTLIER_MULTIPLE = 3.0
VELOCITY_LIMIT_PER_HOUR = 5
CROSS_BORDER_HIGH_VALUE = 200.00


def lookup_transaction(txn_id: str) -> dict | None:
    """Return the seeded transaction with this id, or None."""
    wanted = txn_id.strip().upper()
    for txn in TRANSACTIONS:
        if txn["txn_id"] == wanted:
            return txn
    return None


def merchant_median_amount(merchant: str) -> float:
    """Median ticket for a merchant over the seeded transactions."""
    amounts = [t["amount"] for t in TRANSACTIONS if t["merchant"] == merchant]
    if not amounts:
        raise ValueError(f"unknown merchant {merchant!r}")
    return float(statistics.median(amounts))


def flag_anomalies(transactions: list[dict] | None = None) -> list[dict]:
    """Flag suspicious transactions with a reason per flag.

    Rules (deterministic stand-ins for a trained model):
    - amount outlier: more than 3x the merchant's median ticket;
    - velocity burst: more than 5 transactions by one merchant in one hour;
    - cross-border high value: card country differs from merchant
      country and the amount is over $200.
    """
    txns = TRANSACTIONS if transactions is None else transactions
    flagged: dict[str, list[str]] = {}

    medians = {}
    for txn in txns:
        medians.setdefault(txn["merchant"], merchant_median_amount(txn["merchant"]))

    per_hour: dict[tuple[str, int], list[dict]] = {}
    for txn in txns:
        per_hour.setdefault((txn["merchant"], txn["hour"]), []).append(txn)

    for txn in txns:
        reasons = []
        if txn["amount"] > AMOUNT_OUTLIER_MULTIPLE * medians[txn["merchant"]]:
            reasons.append(
                f"amount ${txn['amount']:.2f} is over "
                f"{AMOUNT_OUTLIER_MULTIPLE:.0f}x the merchant median "
                f"${medians[txn['merchant']]:.2f}")
        if len(per_hour[(txn["merchant"], txn["hour"])]) > VELOCITY_LIMIT_PER_HOUR:
            reasons.append(
                f"velocity burst: {len(per_hour[(txn['merchant'], txn['hour'])])} "
                f"transactions in hour {txn['hour']}")
        if (txn["card_country"] != txn["country"]
                and txn["amount"] > CROSS_BORDER_HIGH_VALUE):
            reasons.append(
                f"cross-border high value: card country {txn['card_country']} "
                f"vs merchant country {txn['country']} at ${txn['amount']:.2f}")
        if reasons:
            flagged[txn["txn_id"]] = reasons

    return [{"txn_id": txn_id, "reasons": reasons}
            for txn_id, reasons in sorted(flagged.items())]


def settlement_date(txn_date: date) -> date:
    """Next business day after the transaction date (T+1)."""
    nxt = txn_date + timedelta(days=1)
    while nxt.weekday() >= 5:  # Saturday or Sunday
        nxt += timedelta(days=1)
    return nxt


def payments_index() -> RetrievalIndex:
    """RAG index over the seeded payments policy passages."""
    return RetrievalIndex(list(PAYMENTS_POLICY_DOCS))


def answer_merchant_question(question: str) -> dict:
    """Answer a merchant question only from policy passages and records.

    Returns ``{"answer": ..., "citations": [doc ids]}``. A transaction id
    in the question pulls that transaction's record in as evidence; any
    number in the answer must come from a retrieved passage or that
    record. Questions with no matching policy passage say so.
    """
    index = payments_index()
    hits = index.retrieve(question, top_k=2)
    citations = [hit["doc_id"] for hit in hits]
    lines = [f"[{hit['doc_id']}] {hit['text']}" for hit in hits]

    txn_match = re.search(r"TXN-\d{4}", question.upper())
    if txn_match:
        txn = lookup_transaction(txn_match.group(0))
        if txn is None:
            lines.append(f"No transaction found for {txn_match.group(0)}.")
        else:
            lines.append(
                f"{txn['txn_id']}: {txn['merchant']} charged "
                f"${txn['amount']:.2f} {txn['currency']} via {txn['channel']}, "
                f"status {txn['status']}.")
    if not lines:
        answer = ("No payments policy passage matches this question. "
                  "Ask about chargebacks, settlement, refunds, card data, "
                  "or dispute evidence.")
    else:
        answer = ("Answer (grounded in retrieved payments policy):\n" +
                  "\n".join(f"- {line}" for line in lines))
    return {"answer": answer, "citations": citations}
