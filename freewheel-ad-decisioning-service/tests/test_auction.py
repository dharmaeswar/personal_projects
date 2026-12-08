"""Tests for pacing and the auction."""

from ad_decisioning.auction import effective_bid, select_winner
from ad_decisioning.models import AdRequest, LineItem
from ad_decisioning.pacing import pacing_factor


def _item(item_id, bid, budget=100.0, spent=0.0, **overrides):
    item = LineItem(
        line_item_id=item_id,
        campaign_id=f"C-{item_id}",
        name=item_id,
        cpm_bid=bid,
        daily_budget=budget,
        **overrides,
    )
    item.spent = spent
    return item


def _req(**overrides):
    base = dict(request_id="R-1", user_id="U-1", device="ctv", geo="US", genre="sports", hour=20)
    base.update(overrides)
    return AdRequest(**base)


def test_pacing_full_strength_when_on_pace():
    assert pacing_factor(spent=40.0, daily_budget=100.0, elapsed_fraction=0.5) == 1.0


def test_pacing_full_strength_when_behind_pace():
    assert pacing_factor(spent=10.0, daily_budget=100.0, elapsed_fraction=0.5) == 1.0


def test_pacing_scales_down_when_ahead_of_pace():
    # Fair share at half the day is 50; spent 80, so factor is 50/80 = 0.625.
    assert pacing_factor(spent=80.0, daily_budget=100.0, elapsed_fraction=0.5) == 0.625


def test_pacing_zero_when_budget_exhausted():
    assert pacing_factor(spent=100.0, daily_budget=100.0, elapsed_fraction=0.5) == 0.0


def test_pacing_zero_budget_is_zero():
    assert pacing_factor(spent=0.0, daily_budget=0.0, elapsed_fraction=0.5) == 0.0


def test_pacing_never_below_floor_while_budget_remains():
    assert pacing_factor(spent=99.0, daily_budget=100.0, elapsed_fraction=0.01) >= 0.05


def test_auction_picks_highest_bid():
    winner, _ = select_winner(_req(), [_item("LI-1", 20.0), _item("LI-2", 35.0)])
    assert winner is not None and winner.line_item_id == "LI-2"


def test_auction_pacing_can_flip_the_winner():
    # LI-2 bids more but is far ahead of pace (spent 90 of 100 at half day);
    # its effective bid drops to 35 * 50/90 = 19.44, below LI-1's 20.
    items = [_item("LI-1", 20.0), _item("LI-2", 35.0, spent=90.0)]
    winner, _ = select_winner(_req(), items, elapsed_fraction=0.5)
    assert winner is not None and winner.line_item_id == "LI-1"


def test_auction_returns_none_when_nothing_is_eligible():
    winner, rejections = select_winner(
        _req(device="mobile"),
        [_item("LI-1", 20.0, devices=frozenset({"ctv"}))],
    )
    assert winner is None
    assert rejections == {"LI-1": "device_mismatch"}


def test_auction_tie_breaks_on_lowest_line_item_id():
    winner, _ = select_winner(_req(), [_item("LI-2", 20.0), _item("LI-1", 20.0)])
    assert winner is not None and winner.line_item_id == "LI-1"


def test_effective_bid_is_zero_after_budget_exhausted():
    assert effective_bid(_item("LI-1", 20.0, spent=100.0), 0.5) == 0.0
