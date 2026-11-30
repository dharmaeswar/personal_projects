"""Tests for ad creation, serving, experimentation and observability."""

from __future__ import annotations

import pytest

from ads_etl.ad_serving import (
    AdError,
    assign_variant,
    build_dashboard,
    create_ad,
    deactivate_ad,
    debug_ad,
    metrics_summary,
    record_event,
    runbook_lines,
    serve_ad,
)


def _ads():
    ads = {}
    create_ad(ads, ad_id="a1", campaign_id="c1", advertiser="Acme",
              bid=2.50, daily_budget=100.0, ad_format="display",
              targeting={"country": "US"})
    create_ad(ads, ad_id="a2", campaign_id="c1", advertiser="Acme",
              bid=4.00, daily_budget=100.0, ad_format="video",
              targeting={"country": "US"})
    return ads


def _request(user_id="u1", country="US", request_id="r1"):
    return {"request_id": request_id, "user_id": user_id,
            "attributes": {"country": country}}


# --- Creation ------------------------------------------------------------

def test_create_ad_starts_active_with_zero_spend():
    ad = create_ad({}, ad_id="a9", campaign_id="c9", advertiser="X",
                   bid=1.0, daily_budget=50.0)
    assert ad["active"] is True
    assert ad["spend"] == 0.0
    assert ad["format"] == "display"


def test_create_ad_rejects_duplicate_id():
    ads = _ads()
    with pytest.raises(AdError, match="already exists"):
        create_ad(ads, ad_id="a1", campaign_id="c1", advertiser="Acme",
                  bid=1.0, daily_budget=10.0)


def test_create_ad_rejects_non_positive_bid_and_budget():
    with pytest.raises(AdError, match="bid must be positive"):
        create_ad({}, ad_id="x", campaign_id="c", advertiser="A",
                  bid=0.0, daily_budget=10.0)
    with pytest.raises(AdError, match="daily_budget must be positive"):
        create_ad({}, ad_id="x", campaign_id="c", advertiser="A",
                  bid=1.0, daily_budget=-5.0)


def test_create_ad_rejects_unknown_format():
    with pytest.raises(AdError, match="unsupported ad format"):
        create_ad({}, ad_id="x", campaign_id="c", advertiser="A",
                  bid=1.0, daily_budget=10.0, ad_format="audio")


# --- Experimentation -----------------------------------------------------

def test_assign_variant_is_deterministic():
    first = assign_variant("user-42", "new-format-test")
    assert assign_variant("user-42", "new-format-test") == first
    assert first in ("control", "treatment")


def test_assign_variant_spreads_users_across_arms():
    variants = {assign_variant(f"user-{i}", "exp") for i in range(50)}
    assert variants == {"control", "treatment"}


# --- Serving -------------------------------------------------------------

def test_serve_picks_highest_bid_among_eligible():
    ads, events = _ads(), []
    response = serve_ad(ads, events, _request())
    assert response["served_ad_id"] == "a2"  # bid 4.00 beats 2.50
    assert response["no_fill"] is False
    assert len(events) == 1
    assert events[0]["event_type"] == "impression"
    assert events[0]["ad_id"] == "a2"


def test_serve_excludes_targeting_mismatch():
    ads, events = _ads(), []
    response = serve_ad(ads, events, _request(country="CA"))
    assert response["served_ad_id"] is None
    assert response["no_fill"] is True
    assert events == []


def test_serve_excludes_deactivated_ad():
    ads, events = _ads(), []
    deactivate_ad(ads, "a2")
    response = serve_ad(ads, events, _request())
    assert response["served_ad_id"] == "a1"


def test_serve_excludes_budget_exhausted_ad():
    ads, events = _ads(), []
    # Spend a2's whole $100 budget via clicks, then it must stop serving.
    serve_ad(ads, events, _request(request_id="r1"))
    record_event(events, ad_id="a2", campaign_id="c1", event_type="click",
                 cpc=100.0, ad_format="video", ads=ads)
    assert ads["a2"]["spend"] == 100.0
    response = serve_ad(ads, events, _request(request_id="r2"))
    assert response["served_ad_id"] == "a1"


def test_serve_carries_experiment_variant():
    ads, events = _ads(), []
    response = serve_ad(ads, events, _request(), experiment="new-format-test")
    assert response["variant"] == assign_variant("u1", "new-format-test")


# --- Events --------------------------------------------------------------

def test_click_without_impression_rejected():
    with pytest.raises(AdError, match="without a matching impression"):
        record_event([], ad_id="a1", campaign_id="c1", event_type="click",
                     cpc=1.0)


def test_click_after_impression_books_spend():
    ads, events = _ads(), []
    serve_ad(ads, events, _request())
    event = record_event(events, ad_id="a2", campaign_id="c1",
                         event_type="click", cpc=2.50, ad_format="video",
                         ads=ads)
    assert event["spend_usd"] == 2.50
    assert ads["a2"]["spend"] == 2.50


def test_second_click_without_second_impression_rejected():
    ads, events = _ads(), []
    serve_ad(ads, events, _request(request_id="r1"))
    record_event(events, ad_id="a2", campaign_id="c1", event_type="click",
                 cpc=1.0, ads=ads)
    with pytest.raises(AdError, match="without a matching impression"):
        record_event(events, ad_id="a2", campaign_id="c1",
                     event_type="click", cpc=1.0, ads=ads)


def test_record_event_rejects_unknown_type():
    with pytest.raises(AdError, match="unsupported event type"):
        record_event([], ad_id="a1", campaign_id="c1", event_type="view")


# --- Dashboards + observability ------------------------------------------

def test_build_dashboard_ctr_and_spend_math():
    ads, events = _ads(), []
    serve_ad(ads, events, _request(request_id="r1"))
    serve_ad(ads, events, _request(request_id="r2"))
    record_event(events, ad_id="a2", campaign_id="c1", event_type="click",
                 cpc=2.50, ad_format="video", ads=ads)
    rows = build_dashboard(events)
    assert len(rows) == 1
    assert rows[0]["campaign_id"] == "c1" and rows[0]["format"] == "video"
    assert rows[0]["impressions"] == 2
    assert rows[0]["clicks"] == 1
    assert rows[0]["ctr"] == 0.5
    assert rows[0]["spend_usd"] == 2.50


def test_metrics_summary_no_fill_rate():
    ads, events = _ads(), []
    serve_ad(ads, events, _request(request_id="r1"))
    serve_ad(ads, events, _request(country="CA", request_id="r2"))
    summary = metrics_summary(events, requests=2)
    assert summary["served"] == 1
    assert summary["no_fill_rate"] == 0.5


def test_debug_ad_returns_ordered_trace():
    ads, events = _ads(), []
    serve_ad(ads, events, _request(request_id="r1"))
    record_event(events, ad_id="a2", campaign_id="c1", event_type="click",
                 cpc=1.0, ads=ads)
    trace = debug_ad("a2", events)
    assert trace["event_count"] == 2
    assert trace["impressions"] == 1 and trace["clicks"] == 1
    assert trace["trace"][0]["event_type"] == "impression"


def test_runbook_has_five_actionable_lines():
    lines = runbook_lines()
    assert len(lines) == 5
    assert all(line[0].isdigit() for line in lines)
