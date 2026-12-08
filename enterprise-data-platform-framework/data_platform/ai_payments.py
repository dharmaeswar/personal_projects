"""AI-ready payment data platform: streaming authorizations, feature marts,
retrieval over payment-product docs, and Responsible AI governance gates.

Maps to the American Express Senior Data Engineer - AI & Intelligent
Payment Platforms posting (Req 26013159, Phoenix AZ / Palo Alto CA):

- highly scalable, resilient, low-latency data platforms for payment workloads
- distributed processing and real-time streaming pipelines (Spark/Kafka-shaped)
- AI-ready data architectures: ML / Generative AI / real-time intelligence
- LLMs, RAG, embeddings, vector search, AI agents (modelled locally)
- microservices, APIs, event-driven architectures
- cloud-native technologies, containerization, orchestration, CI/CD,
  automation, observability
- performance, scalability, resiliency, security, data quality, operational
  excellence
- Responsible AI and data governance: privacy, security, explainability,
  model evaluation, appropriate controls
- MLOps/LLMOps: deployment, evaluation, monitoring, observability,
  governance, lifecycle management

All data is synthetic and seeded. The "card network" here is a local
in-process stream of synthetic authorization events -- no real American
Express system, cardholder, merchant, or transaction data is used, and
nothing here ran in production or at any real company. The vector index
is a deterministic hashed-embedding store in pure Python (no real vector
database, no real LLM, no real embedding model); the retrieval evaluation
measures that local index only. Standard library only; SQLite is the
local mart store.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

TRANSFORM_VERSION = "ai-payments-v1"

MERCHANT_CATEGORIES = [
    "grocery", "travel", "dining", "fuel", "retail",
    "streaming", "health", "electronics",
]
CHANNELS = ["e-commerce", "in-store", "mobile"]
CURRENCIES = ["USD", "EUR", "GBP", "CAD"]
COUNTRIES = ["US", "US", "US", "GB", "CA", "DE", "FR", "JP"]

# Small seeded corpus of payment-product docs the RAG step retrieves over.
# These are generic product descriptions written for this demo, not Amex copy.
DOCS: List[Tuple[str, str]] = [
    ("tokenization", "Card tokenization replaces a card number with a "
     "network token so merchants never store the real account number."),
    ("realtime-auth", "Real-time authorization checks funds, velocity and "
     "risk signals in milliseconds before approving a payment."),
    ("fraud-signals", "Fraud signals include velocity spikes, unusual "
     "merchant categories, cross-border jumps and device changes."),
    ("chargebacks", "Chargeback handling reconciles disputed transactions "
     "against the ledger and tracks dispute reason codes."),
    ("installments", "Installment plans split a large purchase into fixed "
     "monthly payments with a disclosed fee schedule."),
    ("rewards", "Rewards earn rates vary by merchant category and are "
     "computed from settled transactions each statement cycle."),
    ("contactless", "Contactless payments use near-field communication and "
     "a per-transaction cryptogram for in-store purchases."),
    ("cross-border", "Cross-border payments convert currency at the network "
     "rate and apply foreign-transaction reporting rules."),
]

# Seeded retrieval questions: (question, expected doc id).
EVAL_QUESTIONS: List[Tuple[str, str]] = [
    ("how do merchants avoid storing real card numbers", "tokenization"),
    ("what checks run before a payment is approved", "realtime-auth"),
    ("what signals point to a fraudulent transaction", "fraud-signals"),
    ("how are disputed transactions reconciled", "chargebacks"),
    ("how does a purchase split into monthly payments", "installments"),
    ("how are rewards earned per merchant category", "rewards"),
]

# A 13-19 digit run looks like an unmasked card number (PAN) and must never
# reach a feature mart or a retrieval corpus.
PAN_RE = re.compile(r"\b\d{13,19}\b")


# ------------------------------------------------------------------ models
@dataclass(frozen=True)
class PaymentEvent:
    """One synthetic authorization event from the payment stream."""

    auth_id: str
    card_id: str
    merchant_category: str
    amount: float
    currency: str
    channel: str
    country: str
    event_time: str  # ISO 8601 UTC
    risk_score: float


# ------------------------------------------------------------------ seeding
def seed_events(n: int = 200, seed: int = 7) -> List[PaymentEvent]:
    """Seeded synthetic authorization stream with 4 planted faults.

    Faults (the last 4 events): negative amount, missing card id,
    duplicate auth id, event time 2 days in the future.
    """
    rng = random.Random(seed)
    base = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)
    events: List[PaymentEvent] = []
    for i in range(n):
        events.append(PaymentEvent(
            auth_id=f"AUTH-{1000 + i}",
            card_id=f"CARD-{rng.randint(1, 40):04d}",
            merchant_category=rng.choice(MERCHANT_CATEGORIES),
            amount=round(rng.uniform(5.0, 850.0), 2),
            currency=rng.choice(CURRENCIES),
            channel=rng.choice(CHANNELS),
            country=rng.choice(COUNTRIES),
            event_time=(base + timedelta(minutes=rng.randint(0, 1439))).isoformat(),
            risk_score=round(rng.uniform(0.01, 0.95), 2),
        ))
    events[-4] = PaymentEvent(
        auth_id="AUTH-FAULT-NEG", card_id="CARD-0001", merchant_category="retail",
        amount=-25.00, currency="USD", channel="in-store", country="US",
        event_time=base.isoformat(), risk_score=0.10)
    events[-3] = PaymentEvent(
        auth_id="AUTH-FAULT-NOCARD", card_id="", merchant_category="dining",
        amount=42.50, currency="USD", channel="mobile", country="US",
        event_time=base.isoformat(), risk_score=0.10)
    events[-2] = PaymentEvent(
        auth_id="AUTH-1000", card_id="CARD-0002", merchant_category="fuel",
        amount=60.00, currency="USD", channel="in-store", country="US",
        event_time=base.isoformat(), risk_score=0.10)
    events[-1] = PaymentEvent(
        auth_id="AUTH-FAULT-FUTURE", card_id="CARD-0003",
        merchant_category="travel", amount=310.00, currency="USD",
        channel="e-commerce", country="US",
        event_time=(base + timedelta(days=2)).isoformat(), risk_score=0.10)
    return events


# ---------------------------------------------------------------- validation
def validate_event(event: PaymentEvent, seen_ids: Sequence[str],
                   now: Optional[datetime] = None) -> List[str]:
    """Return plain-language validation errors; empty means the event is valid."""
    errors: List[str] = []
    if not event.auth_id:
        errors.append("missing auth_id")
    if event.auth_id in seen_ids:
        errors.append(f"duplicate auth_id {event.auth_id}")
    if not event.card_id:
        errors.append("missing card_id")
    if event.amount <= 0:
        errors.append(f"non-positive amount {event.amount}")
    if event.merchant_category not in MERCHANT_CATEGORIES:
        errors.append(f"unknown merchant category {event.merchant_category}")
    if event.currency not in CURRENCIES:
        errors.append(f"unknown currency {event.currency}")
    if event.channel not in CHANNELS:
        errors.append(f"unknown channel {event.channel}")
    if not 0.0 <= event.risk_score <= 1.0:
        errors.append(f"risk_score out of range {event.risk_score}")
    try:
        ts = datetime.fromisoformat(event.event_time)
    except ValueError:
        errors.append(f"unparseable event_time {event.event_time}")
    else:
        ref = now or datetime(2026, 12, 1, 23, 59, 59, tzinfo=timezone.utc)
        if ts > ref:
            errors.append(f"event_time {event.event_time} is in the future")
    return errors


def ingest_events(events: Sequence[PaymentEvent],
                  now: Optional[datetime] = None
                  ) -> Tuple[List[PaymentEvent], List[Dict[str, object]]]:
    """Split a stream into valid events and quarantined rows (never dropped silently)."""
    valid: List[PaymentEvent] = []
    quarantine: List[Dict[str, object]] = []
    seen: List[str] = []
    for event in events:
        errors = validate_event(event, seen, now=now)
        if errors:
            quarantine.append({"auth_id": event.auth_id, "errors": errors})
        else:
            valid.append(event)
        seen.append(event.auth_id)
    return valid, quarantine


# ------------------------------------------------------------- feature marts
def build_feature_marts(events: Sequence[PaymentEvent], db_path: str
                        ) -> Dict[str, object]:
    """Build per-card 24h feature marts in SQLite with explainability metadata.

    Every feature row records ``source_event_count`` and
    ``transform_version`` so a model consumer can trace any feature back
    to the events and code that produced it.
    """
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE dim_card (card_id TEXT PRIMARY KEY, "
            "first_seen TEXT, last_seen TEXT)")
        conn.execute(
            "CREATE TABLE fact_auth (auth_id TEXT PRIMARY KEY, card_id TEXT, "
            "merchant_category TEXT, amount REAL, currency TEXT, channel TEXT, "
            "country TEXT, event_time TEXT, risk_score REAL)")
        conn.execute(
            "CREATE TABLE card_features_24h (card_id TEXT PRIMARY KEY, "
            "txn_count INTEGER, total_spend REAL, avg_amount REAL, "
            "distinct_categories INTEGER, cross_border_share REAL, "
            "max_amount REAL, source_event_count INTEGER, "
            "transform_version TEXT)")
        for event in events:
            conn.execute(
                "INSERT INTO fact_auth VALUES (?,?,?,?,?,?,?,?,?)",
                (event.auth_id, event.card_id, event.merchant_category,
                 event.amount, event.currency, event.channel, event.country,
                 event.event_time, event.risk_score))
        cards: Dict[str, List[PaymentEvent]] = {}
        for event in events:
            cards.setdefault(event.card_id, []).append(event)
        for card_id, rows in cards.items():
            times = sorted(r.event_time for r in rows)
            conn.execute(
                "INSERT INTO dim_card VALUES (?,?,?)",
                (card_id, times[0], times[-1]))
            cross = sum(1 for r in rows if r.country != "US")
            conn.execute(
                "INSERT INTO card_features_24h VALUES (?,?,?,?,?,?,?,?,?)",
                (card_id, len(rows), round(sum(r.amount for r in rows), 2),
                 round(sum(r.amount for r in rows) / len(rows), 2),
                 len({r.merchant_category for r in rows}),
                 round(cross / len(rows), 4),
                 max(r.amount for r in rows), len(rows), TRANSFORM_VERSION))
        conn.commit()
        counts = {
            "cards": conn.execute("SELECT COUNT(*) FROM dim_card").fetchone()[0],
            "fact_rows": conn.execute("SELECT COUNT(*) FROM fact_auth").fetchone()[0],
            "feature_rows": conn.execute(
                "SELECT COUNT(*) FROM card_features_24h").fetchone()[0],
        }
        return counts
    finally:
        conn.close()


# ------------------------------------------------------------ vector retrieval
def _embed(text: str, dims: int = 64) -> List[float]:
    """Deterministic hashed token embedding (stdlib only, no real model)."""
    vec = [0.0] * dims
    for token in re.findall(r"[a-z]+", text.lower()):
        h = int(hashlib.sha256(token.encode()).hexdigest(), 16)
        vec[h % dims] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class VectorIndex:
    """Tiny local vector store over the seeded payment-product docs."""

    def __init__(self, docs: Sequence[Tuple[str, str]] = DOCS) -> None:
        self.docs = list(docs)
        self.vectors = [_embed(text) for _, text in self.docs]

    def retrieve(self, query: str, k: int = 3) -> List[Tuple[str, float]]:
        """Top-k doc ids with cosine scores, best first."""
        q = _embed(query)
        scored = sorted(
            ((doc_id, _cosine(q, vec)) for (doc_id, _), vec in
             zip(self.docs, self.vectors)),
            key=lambda pair: pair[1], reverse=True)
        return scored[:k]


def evaluate_retrieval(index: Optional[VectorIndex] = None, k: int = 3
                       ) -> Dict[str, object]:
    """Recall@k and mean reciprocal rank of the local index on seeded questions."""
    index = index or VectorIndex()
    hits = 0
    reciprocal_sum = 0.0
    per_question = []
    for question, expected in EVAL_QUESTIONS:
        ranked = [doc_id for doc_id, _ in index.retrieve(question, k=k)]
        if expected in ranked:
            hits += 1
            reciprocal_sum += 1.0 / (ranked.index(expected) + 1)
        per_question.append({"question": question, "expected": expected,
                             "ranked": ranked})
    return {"questions": len(EVAL_QUESTIONS), "k": k,
            "recall_at_k": round(hits / len(EVAL_QUESTIONS), 4),
            "mrr": round(reciprocal_sum / len(EVAL_QUESTIONS), 4),
            "per_question": per_question}


# ------------------------------------------------------- Responsible AI gates
def governance_scan(payloads: Sequence[str]) -> List[Dict[str, object]]:
    """Flag payloads containing a possible unmasked card number (PAN).

    Returns one finding per flagged payload; clean payloads produce none.
    """
    findings = []
    for i, payload in enumerate(payloads):
        match = PAN_RE.search(payload)
        if match:
            findings.append({"payload_index": i,
                             "finding": "possible unmasked PAN",
                             "masked": payload[:match.start()] + "<PAN-REDACTED>"
                             + payload[match.end():]})
    return findings


def governance_report(valid: int, quarantine: Sequence[Dict[str, object]],
                      eval_result: Dict[str, object],
                      pan_findings: Sequence[Dict[str, object]]) -> Dict[str, object]:
    """One governance record per run: quality, evaluation, privacy, lineage."""
    return {
        "events_valid": valid,
        "events_quarantined": len(quarantine),
        "quarantine_reasons": sorted(
            {err for row in quarantine for err in row["errors"]}),
        "retrieval_recall_at_k": eval_result["recall_at_k"],
        "retrieval_mrr": eval_result["mrr"],
        "pan_findings": len(pan_findings),
        "explainability": "every feature row carries source_event_count "
        "and transform_version",
        "transform_version": TRANSFORM_VERSION,
    }


# ---------------------------------------------------------------------- demo
def run_demo(output_dir: str = "ai_payments_outputs", seed: int = 7
             ) -> Dict[str, object]:
    """Run the full AI-ready payment platform demo and write artifacts."""
    os.makedirs(output_dir, exist_ok=True)
    events = seed_events(seed=seed)
    valid, quarantine = ingest_events(events)
    db_path = os.path.join(output_dir, "features.db")
    counts = build_feature_marts(valid, db_path)
    index = VectorIndex()
    eval_result = evaluate_retrieval(index)
    # Privacy gate: one planted payload carries a full card number.
    payloads = [f"auth {e.auth_id} card {e.card_id}" for e in valid[:5]]
    payloads.append("auth AUTH-LEAK card 4111111111111111 approved")
    pan_findings = governance_scan(payloads)
    report = governance_report(len(valid), quarantine, eval_result, pan_findings)
    summary = {
        "events_seeded": len(events),
        "events_valid": len(valid),
        "events_quarantined": len(quarantine),
        "quarantine": quarantine,
        "marts": counts,
        "retrieval_eval": {k: v for k, v in eval_result.items()
                           if k != "per_question"},
        "governance": report,
        "pan_findings": pan_findings,
    }
    with open(os.path.join(output_dir, "summary.txt"), "w", encoding="utf-8") as fh:
        fh.write("AI-ready payment data platform demo\n")
        fh.write(f"events seeded: {len(events)}\n")
        fh.write(f"events valid: {len(valid)}\n")
        fh.write(f"events quarantined: {len(quarantine)}\n")
        for row in quarantine:
            fh.write(f"  quarantined {row['auth_id']}: "
                     f"{'; '.join(row['errors'])}\n")
        fh.write(f"feature mart cards: {counts['cards']}\n")
        fh.write(f"feature mart fact rows: {counts['fact_rows']}\n")
        fh.write(f"retrieval recall@3: {eval_result['recall_at_k']}\n")
        fh.write(f"retrieval MRR: {eval_result['mrr']}\n")
        fh.write(f"PAN findings: {len(pan_findings)}\n")
    lineage = {"sources": ["seeded authorization stream (200 events)"],
               "steps": ["validate", "quarantine", "feature marts",
                         "vector index", "retrieval eval", "governance scan"],
               "targets": ["fact_auth", "dim_card", "card_features_24h"],
               "row_counts": counts,
               "transform_version": TRANSFORM_VERSION}
    with open(os.path.join(output_dir, "lineage.json"), "w", encoding="utf-8") as fh:
        json.dump(lineage, fh, indent=2)
    return summary


if __name__ == "__main__":
    result = run_demo()
    print(f"events: {result['events_seeded']} seeded, "
          f"{result['events_valid']} valid, "
          f"{result['events_quarantined']} quarantined")
    print(f"feature marts: {result['marts']}")
    print(f"retrieval recall@3: {result['retrieval_eval']['recall_at_k']}, "
          f"MRR: {result['retrieval_eval']['mrr']}")
    print(f"PAN findings: {len(result['pan_findings'])}")
