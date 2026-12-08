"""Tests for the CTV view-through attribution pipeline."""

import pytest

from ads_etl.ctv_attribution import (
    Attribution,
    Conversion,
    CTVImpression,
    attribute_conversions,
    build_gold_attribution,
    clean_impressions,
    generate_ctv_events,
    validate_conversion,
    validate_impression,
)

BASE = "2026-12-01T20:00:00"


def imp(event_id="imp-1", household="H1", campaign="C1", creative="CR-1",
        ts=BASE, view=120):
    return CTVImpression(event_id, household, "TV-1", campaign, creative, ts,
                         view_seconds=view)


def conv(conversion_id="conv-1", household="H1", ts="2026-12-03T20:00:00",
         revenue=100.0):
    return Conversion(conversion_id, household, ts, revenue=revenue)


def test_clean_impression_passes_validation():
    assert validate_impression(imp()) is None


def test_null_household_quarantined():
    assert validate_impression(imp(household="")) == "null household_id"


def test_null_campaign_quarantined():
    assert validate_impression(imp(campaign="")) == "null campaign_id"


def test_negative_view_seconds_quarantined():
    assert validate_impression(imp(view=-5)) == "negative view_seconds"


def test_view_over_slot_length_quarantined():
    assert validate_impression(imp(view=3601)) == "view_seconds exceeds slot length"


def test_bad_timestamp_quarantined():
    assert validate_impression(imp(ts="not-a-time")) == "bad event_ts"


def test_duplicate_event_id_quarantined_once():
    clean, quarantined = clean_impressions([imp(), imp()])
    assert len(clean) == 1
    assert [q.reason for q in quarantined] == ["duplicate event_id"]


def test_negative_revenue_conversion_invalid():
    assert validate_conversion(conv(revenue=-1.0)) == "negative revenue"


def test_last_touch_wins_inside_lookback():
    imps = [imp("imp-1", ts="2026-12-01T20:00:00"),
            imp("imp-2", ts="2026-12-02T20:00:00", creative="CR-2")]
    attributed, unattributed = attribute_conversions(imps, [conv()])
    assert len(attributed) == 1
    assert attributed[0].impression_event_id == "imp-2"
    assert attributed[0].creative_id == "CR-2"
    assert unattributed == []


def test_impression_after_conversion_does_not_attribute():
    imps = [imp(ts="2026-12-04T20:00:00")]
    attributed, unattributed = attribute_conversions(imps, [conv()])
    assert attributed == []
    assert len(unattributed) == 1


def test_impression_outside_lookback_does_not_attribute():
    imps = [imp(ts="2026-11-20T20:00:00")]
    attributed, unattributed = attribute_conversions(imps, [conv()])
    assert attributed == []
    assert len(unattributed) == 1


def test_skipped_impression_below_exposure_floor_does_not_attribute():
    imps = [imp(view=2)]
    attributed, unattributed = attribute_conversions(imps, [conv()])
    assert attributed == []
    assert len(unattributed) == 1


def test_other_household_impression_does_not_attribute():
    imps = [imp(household="H9")]
    attributed, unattributed = attribute_conversions(imps, [conv()])
    assert attributed == []
    assert len(unattributed) == 1


def test_custom_lookback_window():
    imps = [imp(ts="2026-11-20T20:00:00")]
    attributed, _ = attribute_conversions(imps, [conv()], lookback_days=14)
    assert len(attributed) == 1


def test_days_to_convert_computed():
    attributed, _ = attribute_conversions([imp()], [conv()])
    assert attributed[0].days_to_convert == pytest.approx(2.0)


def test_gold_aggregation_sums_revenue_per_campaign():
    atts = [
        Attribution("c1", "H1", "C1", "CR-1", "i1", BASE, "2026-12-03T20:00:00", 100.0, 2.0),
        Attribution("c2", "H2", "C1", "CR-1", "i2", BASE, "2026-12-03T20:00:00", 50.0, 2.0),
        Attribution("c3", "H3", "C2", "CR-3", "i3", BASE, "2026-12-03T20:00:00", 80.0, 2.0),
    ]
    gold = build_gold_attribution(atts)
    assert gold[0]["campaign_id"] == "C1"
    assert gold[0]["conversions"] == 2
    assert gold[0]["revenue"] == pytest.approx(150.0)
    assert gold[1]["campaign_id"] == "C2"
    assert gold[1]["revenue"] == pytest.approx(80.0)


def test_gold_empty_when_nothing_attributed():
    assert build_gold_attribution([]) == []


def test_seeded_demo_data_attributes_one_of_three():
    impressions, conversions = generate_ctv_events()
    clean, quarantined = clean_impressions(impressions)
    assert len(clean) == 4
    assert len(quarantined) == 3
    attributed, unattributed = attribute_conversions(clean, conversions)
    assert len(attributed) == 1
    assert attributed[0].conversion_id == "conv-001"
    assert attributed[0].campaign_id == "C1"
    assert len(unattributed) == 2
    gold = build_gold_attribution(attributed)
    assert gold == [{"campaign_id": "C1", "conversions": 1, "revenue": 150.0,
                     "avg_revenue": 150.0}]
