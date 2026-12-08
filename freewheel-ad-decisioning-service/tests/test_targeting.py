"""Tests for targeting eligibility."""

from ad_decisioning.models import AdRequest, LineItem
from ad_decisioning.targeting import is_eligible


def _item(**overrides):
    base = dict(
        line_item_id="LI-1",
        campaign_id="C-1",
        name="Sports CTV",
        cpm_bid=25.0,
        daily_budget=100.0,
    )
    base.update(overrides)
    return LineItem(**base)


def _req(**overrides):
    base = dict(
        request_id="R-1",
        user_id="U-1",
        device="ctv",
        geo="US",
        genre="sports",
        hour=20,
    )
    base.update(overrides)
    return AdRequest(**base)


def test_fully_matching_request_is_eligible():
    ok, reason = is_eligible(_item(), _req())
    assert ok and reason == "eligible"


def test_device_mismatch_rejected():
    ok, reason = is_eligible(_item(devices=frozenset({"mobile"})), _req())
    assert not ok and reason == "device_mismatch"


def test_genre_mismatch_rejected():
    ok, reason = is_eligible(_item(genres=frozenset({"news"})), _req())
    assert not ok and reason == "genre_mismatch"


def test_geo_mismatch_rejected():
    ok, reason = is_eligible(_item(geos=frozenset({"CA"})), _req())
    assert not ok and reason == "geo_mismatch"


def test_outside_daypart_rejected():
    ok, reason = is_eligible(_item(daypart_start=18, daypart_end=23), _req(hour=10))
    assert not ok and reason == "outside_daypart"


def test_daypart_start_is_inclusive_end_is_exclusive():
    item = _item(daypart_start=18, daypart_end=23)
    assert is_eligible(item, _req(hour=18))[0]
    assert not is_eligible(item, _req(hour=23))[0]


def test_overnight_daypart_wraps_midnight():
    item = _item(daypart_start=22, daypart_end=2)
    assert is_eligible(item, _req(hour=23))[0]
    assert is_eligible(item, _req(hour=1))[0]
    assert not is_eligible(item, _req(hour=10))[0]


def test_frequency_cap_blocks_after_cap_impressions():
    item = _item(frequency_cap=2)
    counts = {"U-1": {"LI-1": 2}}
    ok, reason = is_eligible(item, _req(), counts)
    assert not ok and reason == "frequency_cap"
    counts = {"U-1": {"LI-1": 1}}
    assert is_eligible(item, _req(), counts)[0]


def test_exhausted_budget_rejected():
    item = _item(daily_budget=10.0)
    item.spent = 10.0
    ok, reason = is_eligible(item, _req())
    assert not ok and reason == "budget_exhausted"
