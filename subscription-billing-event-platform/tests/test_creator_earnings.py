import pytest

from subscription_billing.creator_earnings import (
    Creator,
    CreatorEarningsService,
    split,
)

NOW = 1_800_000_000  # 2027-01-15 UTC
DAY = 24 * 3600


def make_service(program="partner"):
    svc = CreatorEarningsService()
    svc.register_creator(Creator("creator-1", program=program,
                                 followers=5_000, streamed_hours=200))
    return svc


def test_split_rounds_half_up_and_sums_to_gross():
    assert split(499, 60) == (299, 200)   # 299.4 -> 299
    assert split(525, 50) == (263, 262)   # 262.5 -> 263 half-up
    for gross in (1, 99, 100, 12_345):
        creator, platform = split(gross, 70)
        assert creator + platform == gross


def test_program_tier_changes_subscription_split():
    svc = CreatorEarningsService()
    svc.register_creator(Creator("a", program="affiliate"))
    svc.register_creator(Creator("p", program="plus"))
    assert svc.record_event("e1", "a", "subscription", 1000, NOW).creator_share_minor == 500
    assert svc.record_event("e2", "p", "subscription", 1000, NOW).creator_share_minor == 700


def test_event_replay_never_double_pays():
    svc = make_service()
    first = svc.record_event("sub-1", "creator-1", "subscription", 499, NOW)
    replay = svc.record_event("sub-1", "creator-1", "subscription", 499, NOW)
    assert replay is first
    assert svc.balance_minor("creator-1") == first.creator_share_minor


def test_unknown_source_and_nonpositive_gross_rejected():
    svc = make_service()
    with pytest.raises(ValueError):
        svc.record_event("x", "creator-1", "merch", 100, NOW)
    with pytest.raises(ValueError):
        svc.record_event("y", "creator-1", "ads", 0, NOW)
    with pytest.raises(ValueError):
        svc.record_event("z", "nobody", "ads", 100, NOW)


def test_reversal_claws_back_exactly_once():
    svc = make_service()
    svc.record_event("bits-1", "creator-1", "bits", 10_000, NOW)
    assert svc.balance_minor("creator-1") == 8_000
    svc.reverse_event("bits-1")
    svc.reverse_event("bits-1")  # repeat reversal is a no-op
    assert svc.balance_minor("creator-1") == 0
    assert svc.platform_revenue_minor() == 0


def test_payout_respects_hold_and_threshold():
    svc = make_service()
    svc.record_event("sub-1", "creator-1", "subscription", 10_000, NOW)
    # Still inside the 15-day hold: nothing pays out.
    assert svc.run_payout("pay-1", "creator-1", NOW + 14 * DAY) is None
    # Cleared and above the $50 threshold: pays the full cleared balance.
    payout = svc.run_payout("pay-2", "creator-1", NOW + 16 * DAY)
    assert payout.amount_minor == 6_000
    assert svc.balance_minor("creator-1") == 0


def test_payout_below_threshold_waits():
    svc = make_service()
    svc.record_event("ads-1", "creator-1", "ads", 1_000, NOW)  # $5.50 share
    assert svc.run_payout("pay-1", "creator-1", NOW + 30 * DAY) is None
    assert svc.balance_minor("creator-1") == 550


def test_payout_replay_is_idempotent():
    svc = make_service()
    svc.record_event("sub-1", "creator-1", "subscription", 20_000, NOW)
    first = svc.run_payout("pay-1", "creator-1", NOW + 30 * DAY)
    replay = svc.run_payout("pay-1", "creator-1", NOW + 31 * DAY)
    assert replay is first
    assert svc.balance_minor("creator-1") == 0


def test_held_events_do_not_block_cleared_payout():
    svc = make_service()
    svc.record_event("old", "creator-1", "subscription", 20_000, NOW)
    svc.record_event("new", "creator-1", "subscription", 20_000, NOW + 20 * DAY)
    payout = svc.run_payout("pay-1", "creator-1", NOW + 20 * DAY)
    assert payout.amount_minor == 12_000  # only the cleared event
    assert svc.balance_minor("creator-1") == 12_000  # held share remains


def test_eligibility_and_promotion():
    svc = CreatorEarningsService()
    assert svc.eligible_program(10, 1) is None
    assert svc.eligible_program(50, 8) == "affiliate"
    assert svc.eligible_program(5_000, 200) == "partner"
    assert svc.eligible_program(50_000, 900) == "plus"
    svc.register_creator(Creator("c", program="affiliate",
                                 followers=50_000, streamed_hours=900))
    assert svc.promote_if_eligible("c") == "plus"
    # Promotion never demotes.
    svc.creators["c"].followers = 0
    assert svc.promote_if_eligible("c") == "plus"


def test_analytics_by_source_and_month():
    svc = make_service()
    svc.record_event("s1", "creator-1", "subscription", 10_000, NOW)
    svc.record_event("a1", "creator-1", "ads", 10_000, NOW)
    svc.record_event("b1", "creator-1", "bits", 10_000, NOW + 40 * DAY)
    svc.record_event("x1", "creator-1", "extension", 10_000, NOW)
    svc.reverse_event("x1")
    by_source = svc.earnings_by_source("creator-1")
    assert by_source == {"subscription": 6_000, "ads": 5_500,
                         "bits": 8_000, "extension": 0}
    by_month = svc.earnings_by_month("creator-1")
    assert list(by_month.values()) == [11_500, 8_000]
    assert svc.platform_revenue_minor() == 4_000 + 4_500 + 2_000


def test_duplicate_creator_and_bad_program_rejected():
    svc = make_service()
    with pytest.raises(ValueError):
        svc.register_creator(Creator("creator-1"))
    with pytest.raises(ValueError):
        svc.register_creator(Creator("c2", program="diamond"))
