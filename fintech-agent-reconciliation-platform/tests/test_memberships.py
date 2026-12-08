"""Tests for the Commerce Memberships extension (Twitch SDE I, Commerce).

Covers plans, lifecycle, gifting, proration, idempotent charges, and
creator-payout reconciliation. Run:  pytest tests/test_memberships.py
"""

import pytest

from fintech_agents.ledger import BankLine
from fintech_agents.memberships import (
    PLANS,
    MembershipsService,
)

CHANNEL = "cozygames"


@pytest.fixture
def svc() -> MembershipsService:
    return MembershipsService()


def test_plan_prices_are_twitch_list_prices():
    assert PLANS == {"TIER1": 499, "TIER2": 999, "TIER3": 2499, "TURBO": 899}


def test_subscribe_creates_active_sub_and_charge(svc):
    sub, charge = svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                                idempotency_key="k-1")
    assert sub.status == "active"
    assert sub.plan == "TIER1"
    assert sub.start_date == "2026-11-01"
    assert sub.renew_date == "2026-12-01"
    assert charge.amount_minor == 499
    assert charge.kind == "subscription"


def test_unknown_plan_rejected(svc):
    with pytest.raises(ValueError):
        svc.subscribe("viewer-1", CHANNEL, "TIER9", "2026-11-01",
                      idempotency_key="k-bad")


def test_charge_is_idempotent(svc):
    sub, first = svc.subscribe("viewer-1", CHANNEL, "TIER2", "2026-11-01",
                               idempotency_key="k-dup")
    # Retrying the same subscribe returns the original sub and charge:
    # no duplicate sub, no double charge.
    sub2, second = svc.subscribe("viewer-1", CHANNEL, "TIER2", "2026-11-01",
                                 idempotency_key="k-dup")
    assert second.charge_id == first.charge_id
    assert sub2.sub_id == sub.sub_id
    assert len(svc.subs) == 1
    assert len(svc.charges) == 1
    # Same for a retried renewal: one charge, period advanced once.
    renewed = svc.renew(sub.sub_id, "2026-12-01", idempotency_key="k-ren")
    retried = svc.renew(sub.sub_id, "2026-12-01", idempotency_key="k-ren")
    assert renewed is not None and retried is not None
    assert renewed.charge_id == retried.charge_id
    assert sub.renew_date == "2026-12-31"
    assert len([c for c in svc.charges if c.kind == "renewal"]) == 1


def test_renew_advances_period_and_charges_again(svc):
    sub, _ = svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                           idempotency_key="k-1")
    charge = svc.renew(sub.sub_id, "2026-12-01", idempotency_key="k-2")
    assert charge is not None and charge.amount_minor == 499
    assert charge.kind == "renewal"
    assert sub.renew_date == "2026-12-31"
    assert len(svc.charges) == 2


def test_cancel_stays_active_until_period_end_and_stops_renewal(svc):
    sub, _ = svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                           idempotency_key="k-1")
    svc.cancel(sub.sub_id)
    assert sub.status == "cancelled"
    assert sub.renew_date == "2026-12-01"  # paid period is kept
    assert svc.renew(sub.sub_id, "2026-12-01", idempotency_key="k-2") is None
    assert len(svc.charges) == 1


def test_gift_subs_anonymous_and_named(svc):
    subs, charges = svc.gift_subs("gifter-1", CHANNEL, "TIER1", 5,
                                  "2026-11-02", anonymous=True)
    assert len(subs) == 5 and len(charges) == 5
    assert all(s.gifted_by is None and s.anonymous_gift for s in subs)
    assert all(s.viewer_id == "" for s in subs)  # unclaimed community gifts
    assert sum(c.amount_minor for c in charges) == 5 * 499

    subs2, _ = svc.gift_subs("gifter-2", CHANNEL, "TIER2", 1,
                             "2026-11-02", anonymous=False)
    assert subs2[0].gifted_by == "gifter-2"
    assert not subs2[0].anonymous_gift


def test_gift_count_must_be_positive(svc):
    with pytest.raises(ValueError):
        svc.gift_subs("gifter-1", CHANNEL, "TIER1", 0, "2026-11-02")


def test_tier_upgrade_proration_charges_difference_for_days_left(svc):
    sub, _ = svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                           idempotency_key="k-1")
    # 15 days left of a 30-day period: (999 - 499) * 15 / 30 = 250.
    adj = svc.change_tier(sub.sub_id, "TIER2", "2026-11-16",
                          idempotency_key="k-prorate")
    assert adj is not None
    assert adj.amount_minor == 250
    assert adj.kind == "proration"
    assert sub.plan == "TIER2"


def test_tier_downgrade_proration_is_a_credit(svc):
    sub, _ = svc.subscribe("viewer-1", CHANNEL, "TIER3", "2026-11-01",
                           idempotency_key="k-1")
    # 15 days left: (499 - 2499) * 15 / 30 = -1000 credit.
    adj = svc.change_tier(sub.sub_id, "TIER1", "2026-11-16",
                          idempotency_key="k-prorate")
    assert adj is not None
    assert adj.amount_minor == -1000
    assert sub.plan == "TIER1"


def test_change_tier_on_cancelled_sub_rejected(svc):
    sub, _ = svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                           idempotency_key="k-1")
    svc.cancel(sub.sub_id)
    with pytest.raises(ValueError):
        svc.change_tier(sub.sub_id, "TIER2", "2026-11-10",
                        idempotency_key="k-prorate")


def test_monthly_payout_splits_revenue_at_rev_share(svc):
    svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                  idempotency_key="k-1")
    svc.subscribe("viewer-2", CHANNEL, "TIER2", "2026-11-01",
                  idempotency_key="k-2")
    svc.gift_subs("gifter-1", CHANNEL, "TIER1", 2, "2026-11-02",
                  anonymous=True)
    payout = svc.monthly_payout(CHANNEL, "2026-11", "2026-12-01")
    assert payout.gross_minor == 499 + 999 + 2 * 499  # 2496
    assert payout.creator_share_minor == 1248  # 50%
    assert payout.platform_share_minor == 1248
    assert payout.charge_count == 4
    assert payout.sub_count == 4


def test_monthly_payout_plus_rev_share(svc):
    svc = MembershipsService(rev_share=0.60)
    svc.subscribe("viewer-1", CHANNEL, "TIER3", "2026-11-01",
                  idempotency_key="k-1")
    payout = svc.monthly_payout(CHANNEL, "2026-11", "2026-12-01")
    assert payout.gross_minor == 2499
    assert payout.creator_share_minor == 1499  # 60% of 2499, rounded


def test_payout_reconciliation_all_matched(svc):
    svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                  idempotency_key="k-1")
    payout = svc.monthly_payout(CHANNEL, "2026-11", "2026-12-01")
    result = svc.reconcile_payouts([payout], [payout.expected_bank_line])
    assert len(result.matches) == 1
    assert not result.unmatched_ledger
    assert not result.unmatched_bank
    assert not result.mismatches
    assert result.match_rate == 1.0


def test_payout_reconciliation_flags_missing_bank_line(svc):
    svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                  idempotency_key="k-1")
    payout = svc.monthly_payout(CHANNEL, "2026-11", "2026-12-01")
    result = svc.reconcile_payouts([payout], [])  # bank never paid out
    assert len(result.unmatched_ledger) == 1
    assert result.match_rate == 0.0


def test_payout_reconciliation_flags_wrong_amount(svc):
    svc.subscribe("viewer-1", CHANNEL, "TIER1", "2026-11-01",
                  idempotency_key="k-1")
    payout = svc.monthly_payout(CHANNEL, "2026-11", "2026-12-01")
    wrong = BankLine("bank-wrong", payout.expected_bank_line.reference,
                     payout.creator_share_minor - 100, "2026-12-01")
    result = svc.reconcile_payouts([payout], [wrong])
    assert len(result.mismatches) == 1
