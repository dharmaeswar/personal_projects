"""Tests for the CTV relationship-graph serving layer."""

import pytest

from ads_etl.ctv_attribution import CTVImpression, clean_impressions, generate_ctv_events
from ads_etl.ctv_serving import (
    build_graph,
    campaigns_for_creative,
    campaigns_for_household,
    creatives_for_campaign,
    graph_stats,
    households_for_campaign,
    refresh_graph,
    top_campaigns_by_reach,
)

BASE = "2026-12-01T20:00:00"


def imp(event_id, household, campaign, creative, view=120):
    return CTVImpression(event_id, household, "TV-1", campaign, creative, BASE,
                         view_seconds=view)


def test_graph_indexes_household_campaign_edges():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1"), imp("i2", "H1", "C1", "CR-1"),
                         imp("i3", "H1", "C2", "CR-2")])
    assert campaigns_for_household(graph, "H1") == [("C1", 2), ("C2", 1)]


def test_households_for_campaign_counts_impressions():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1"), imp("i2", "H2", "C1", "CR-1"),
                         imp("i3", "H1", "C1", "CR-2")])
    assert households_for_campaign(graph, "C1") == [("H1", 2), ("H2", 1)]


def test_unknown_household_raises_key_error():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1")])
    with pytest.raises(KeyError):
        campaigns_for_household(graph, "H9")


def test_unknown_campaign_raises_key_error():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1")])
    with pytest.raises(KeyError):
        households_for_campaign(graph, "C9")


def test_creatives_for_campaign_sorted():
    graph = build_graph([imp("i1", "H1", "C1", "CR-2"), imp("i2", "H1", "C1", "CR-1")])
    assert creatives_for_campaign(graph, "C1") == ["CR-1", "CR-2"]


def test_campaigns_for_creative():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1"), imp("i2", "H2", "C2", "CR-1")])
    assert campaigns_for_creative(graph, "CR-1") == ["C1", "C2"]


def test_top_campaigns_ranked_by_reach():
    graph = build_graph([
        imp("i1", "H1", "C1", "CR-1"), imp("i2", "H2", "C1", "CR-1"),
        imp("i3", "H1", "C2", "CR-2"),
    ])
    top = top_campaigns_by_reach(graph, n=2)
    assert top[0]["campaign_id"] == "C1"
    assert top[0]["households_reached"] == 2
    assert top[1]["campaign_id"] == "C2"
    assert top[1]["households_reached"] == 1


def test_top_campaigns_rejects_non_positive_n():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1")])
    with pytest.raises(ValueError):
        top_campaigns_by_reach(graph, n=0)


def test_refresh_bumps_version_and_rebuilds():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1")], version=3)
    refreshed = refresh_graph(graph, [imp("i2", "H2", "C2", "CR-2")])
    assert refreshed.version == 4
    assert graph_stats(refreshed)["households"] == 1
    assert graph_stats(refreshed)["campaigns"] == 1
    with pytest.raises(KeyError):
        campaigns_for_household(refreshed, "H1")


def test_graph_stats_counts():
    graph = build_graph([imp("i1", "H1", "C1", "CR-1"), imp("i2", "H2", "C1", "CR-2")],
                        version=2)
    stats = graph_stats(graph)
    assert stats == {"version": 2, "impressions_indexed": 2, "households": 2,
                     "campaigns": 1, "creatives": 2}


def test_seeded_demo_data_graph():
    impressions, _ = generate_ctv_events()
    clean, _ = clean_impressions(impressions)
    graph = build_graph(clean)
    assert campaigns_for_household(graph, "H1") == [("C1", 3)]
    assert households_for_campaign(graph, "C2") == [("H2", 1)]
