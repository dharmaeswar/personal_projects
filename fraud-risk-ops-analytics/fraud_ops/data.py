"""Seeded synthetic fraud-case data for consumer banking / lending.

One row = one fraud case worked by Risk Operations. Fields mirror what an
ops analytics warehouse holds: when the case opened, product and channel,
fraud pattern, amounts, queue and handler, SLA clock, outcome, and whether
the customer disputed the decision.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

SEED = 25063
N_DAYS = 90
POLICY_DAY = 45  # day index of the policy change (step-up auth on high-risk CNP)
START = date(2026, 8, 1)

PRODUCTS = ("credit_card", "personal_loan", "deposit_account")
CHANNELS = ("card_not_present", "card_present", "online_banking", "mobile_app", "branch")
PATTERNS = (
    "card_testing",
    "account_takeover",
    "synthetic_identity",
    "mule_account",
    "first_party_fraud",
    "friendly_fraud",
)
QUEUES = ("fraud_review", "disputes", "high_risk", "standard")
OUTCOMES = ("confirmed_fraud", "legitimate", "inconclusive")

# SLA targets (hours) per queue.
SLA_HOURS = {"fraud_review": 24, "disputes": 72, "high_risk": 8, "standard": 48}

# Base daily case volume and fraud-pattern mix before the policy change.
BASE_DAILY_CASES = 26
# Post-policy, high-risk card-not-present step-up auth cuts card-testing
# volume in that channel only; other channels keep the pre-policy mix, so
# they form a clean control segment for the policy read.
POST_DAILY_CASES = 24
PRE_PATTERN_MIX = {
    "card_testing": 0.30,
    "account_takeover": 0.22,
    "synthetic_identity": 0.12,
    "mule_account": 0.10,
    "first_party_fraud": 0.14,
    "friendly_fraud": 0.12,
}
POST_PATTERN_MIX = {
    "card_testing": 0.14,
    "account_takeover": 0.24,
    "synthetic_identity": 0.13,
    "mule_account": 0.11,
    "first_party_fraud": 0.20,
    "friendly_fraud": 0.18,
}
# P(confirmed fraud | pattern) — used to label outcomes realistically.
FRAUD_RATE = {
    "card_testing": 0.82,
    "account_takeover": 0.74,
    "synthetic_identity": 0.68,
    "mule_account": 0.61,
    "first_party_fraud": 0.45,
    "friendly_fraud": 0.28,
}
# P(customer disputes the decision | outcome).
DISPUTE_RATE = {"confirmed_fraud": 0.06, "legitimate": 0.22, "inconclusive": 0.18}


@dataclass(frozen=True)
class Case:
    case_id: str
    opened: date
    product: str
    channel: str
    pattern: str
    amount_usd: float
    queue: str
    handler: str
    sla_hours: int
    hours_to_resolve: float
    outcome: str
    disputed: bool
    policy_era: str  # "pre" or "post"
    # Fraud-pattern signals the triage agent reads.
    new_device: bool = False
    night_hours: bool = False
    velocity_1h: int = 1
    cross_border: bool = False


def _pick(rng: random.Random, mix: dict[str, float]) -> str:
    roll = rng.random()
    total = 0.0
    for key, weight in mix.items():
        total += weight
        if roll <= total:
            return key
    return list(mix)[-1]


def generate_cases(seed: int = SEED, n_days: int = N_DAYS) -> list[Case]:
    """Generate the full seeded case set (deterministic for a given seed)."""
    rng = random.Random(seed)
    cases: list[Case] = []
    handlers = [f"analyst_{i:02d}" for i in range(1, 13)]
    seq = 0
    for day in range(n_days):
        opened = START + timedelta(days=day)
        era = "pre" if day < POLICY_DAY else "post"
        daily = BASE_DAILY_CASES if era == "pre" else POST_DAILY_CASES
        # Small seeded weekday wobble so throughput is not perfectly flat.
        daily += rng.choice((-2, -1, 0, 0, 1, 2))
        for _ in range(daily):
            seq += 1
            product = rng.choices(
                PRODUCTS, weights=(0.55, 0.25, 0.20), k=1
            )[0]
            channel = rng.choices(
                CHANNELS, weights=(0.38, 0.18, 0.20, 0.18, 0.06), k=1
            )[0]
            # The policy touches card-not-present only: its pattern mix
            # shifts post-policy, every other channel keeps the pre mix.
            chan_mix = (
                POST_PATTERN_MIX
                if era == "post" and channel == "card_not_present"
                else PRE_PATTERN_MIX
            )
            pattern = _pick(rng, chan_mix)
            queue = rng.choices(
                QUEUES, weights=(0.42, 0.18, 0.16, 0.24), k=1
            )[0]
            amount = round(rng.lognormvariate(5.2, 1.1), 2)
            outcome_roll = rng.random()
            if outcome_roll < FRAUD_RATE[pattern]:
                outcome = "confirmed_fraud"
            elif outcome_roll < FRAUD_RATE[pattern] + 0.10:
                outcome = "inconclusive"
            else:
                outcome = "legitimate"
            # Post-policy step-up authentication on high-risk
            # card-not-present transactions blocks a share of fraud
            # attempts: the genuine customer verifies (legitimate) or the
            # attempt is stopped before it becomes a confirmed fraud case.
            if (
                era == "post"
                and channel == "card_not_present"
                and outcome == "confirmed_fraud"
                and rng.random() < 0.25
            ):
                outcome = "legitimate"
            disputed = rng.random() < DISPUTE_RATE[outcome]
            sla = SLA_HOURS[queue]
            # Resolution time: lognormal around 60% of SLA, with a long tail
            # so a realistic share of cases breach SLA.
            hours = round(rng.lognormvariate(2.9, 0.9), 1)
            if outcome == "confirmed_fraud" and pattern in (
                "synthetic_identity",
                "account_takeover",
            ):
                hours = round(hours * 1.35, 1)
            cases.append(
                Case(
                    case_id=f"FR-{opened:%Y%m%d}-{seq:05d}",
                    opened=opened,
                    product=product,
                    channel=channel,
                    pattern=pattern,
                    amount_usd=amount,
                    queue=queue,
                    handler=rng.choice(handlers),
                    sla_hours=sla,
                    hours_to_resolve=hours,
                    outcome=outcome,
                    disputed=disputed,
                    policy_era=era,
                    new_device=rng.random() < 0.31,
                    night_hours=rng.random() < 0.22,
                    velocity_1h=rng.choices((1, 2, 3, 5, 8, 12), weights=(0.5, 0.22, 0.12, 0.08, 0.05, 0.03), k=1)[0],
                    cross_border=rng.random() < 0.19,
                )
            )
    return cases


def policy_change_date() -> date:
    return START + timedelta(days=POLICY_DAY)
