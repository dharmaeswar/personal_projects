"""Tests for the strategic-intelligence signal scanner (marketintel.signals)."""

from marketintel.signals import (
    ROUTE_AT,
    WATCH_AT,
    Signal,
    deep_dive,
    run_scan,
    scan_coverage,
    score_signal,
    seed_signals,
    signals_to_raw_records,
    triage_signals,
    weekly_brief,
)


def _sig(**kw):
    base = dict(
        id="T-01",
        date="2026-11-10",
        kind="analyst_report",
        source="test wire",
        company="Test Co",
        topic="AI",
        headline="test headline",
        summary="test summary",
        relevance=0.5,
        novelty=0.5,
        reliability=0.5,
    )
    base.update(kw)
    return Signal(**base)


def test_score_weights_relevance_dominant():
    s = _sig(relevance=1.0, novelty=0.0, reliability=0.0)
    assert score_signal(s) == 0.4


def test_score_weights_novelty_and_reliability():
    assert score_signal(_sig(relevance=0.0, novelty=1.0, reliability=0.0)) == 0.3
    assert score_signal(_sig(relevance=0.0, novelty=0.0, reliability=1.0)) == 0.3


def test_score_stays_in_range():
    assert score_signal(_sig(relevance=1.0, novelty=1.0, reliability=1.0)) == 1.0
    assert score_signal(_sig(relevance=0.0, novelty=0.0, reliability=0.0)) == 0.0


def test_triage_routes_at_threshold():
    routed = triage_signals([_sig(relevance=1.0, novelty=1.0, reliability=0.0)])["routed"]
    assert len(routed) == 1  # 0.4 + 0.3 = 0.70 == ROUTE_AT
    assert ROUTE_AT == 0.70


def test_triage_sorts_routed_by_score_descending():
    high = _sig(id="H", relevance=1.0, novelty=1.0, reliability=1.0)
    low = _sig(id="L", relevance=1.0, novelty=1.0, reliability=0.0)
    routed = triage_signals([low, high])["routed"]
    assert [s.id for s in routed] == ["H", "L"]


def test_triage_watchlist_band_and_noise():
    watch = _sig(id="W", relevance=0.5, novelty=0.5, reliability=0.5)  # 0.5
    noise = _sig(id="N", relevance=0.2, novelty=0.2, reliability=0.2)  # 0.2
    out = triage_signals([watch, noise])
    assert [s.id for s in out["watchlist"]] == ["W"]
    assert [s.id for s in out["noise"]] == ["N"]
    assert WATCH_AT == 0.45


def test_triage_empty_feed():
    assert triage_signals([]) == {"routed": [], "watchlist": [], "noise": []}


def test_seed_feed_is_deterministic_and_valid():
    first, second = seed_signals(), seed_signals()
    assert first == second
    assert len(first) == 14
    for s in first:
        assert s.kind in (
            "vc_funding", "analyst_report", "tech_chatter",
            "competitor_news", "filing_disclosure", "regulatory",
        )
        assert 0.0 <= score_signal(s) <= 1.0


def test_seed_triage_counts():
    out = triage_signals(seed_signals())
    assert len(out["routed"]) == 11
    assert len(out["watchlist"]) == 2
    assert len(out["noise"]) == 1
    assert out["routed"][0].id == "SIG-01"  # highest score, 0.875
    assert {s.id for s in out["noise"]} == {"SIG-08"}


def test_weekly_brief_counts_add_up_and_top_is_highest():
    brief = weekly_brief(seed_signals(), "2026-W47")
    assert brief["scanned"] == 14
    assert brief["routed"] + brief["watchlist"] + brief["noise"] == 14
    assert sum(brief["by_kind"].values()) == 14
    assert sum(brief["by_topic"].values()) == 14
    assert brief["top_signals"][0]["id"] == "SIG-01"
    assert brief["top_signals"][0]["score"] == 0.875


def test_weekly_brief_empty_feed():
    brief = weekly_brief([], "2026-W47")
    assert brief["scanned"] == 0
    assert brief["pulse"] == "No signals scanned this week."


def test_deep_dive_filters_and_orders_timeline():
    dive = deep_dive(seed_signals(), company="Beacon Analytics", topic="AI")
    assert dive["signals"] == 2
    dates = [row["date"] for row in dive["timeline"]]
    assert dates == sorted(dates)
    assert dive["timeline"][0]["headline"].startswith("Beacon Analytics raises")
    assert dive["key_findings"][0]["id"] == "SIG-01"


def test_deep_dive_unknown_company_is_honest_gap():
    dive = deep_dive(seed_signals(), company="No Such Company")
    assert dive["signals"] == 0
    assert dive["timeline"] == []
    assert "widen the source list" in dive["open_questions"][0]


def test_deep_dive_needs_company_or_topic():
    import pytest

    with pytest.raises(ValueError):
        deep_dive(seed_signals())


def test_scan_coverage_reports_all_kinds():
    cov = scan_coverage(seed_signals())
    assert cov["signals_scanned"] == 14
    assert cov["kinds_covered"] == 6
    assert cov["kinds_missing"] == []
    assert cov["routed_share"] == round(11 / 14, 3)
    assert cov["noise_share"] == round(1 / 14, 3)


def test_signals_convert_to_raw_records():
    records = signals_to_raw_records(triage_signals(seed_signals())["routed"])
    assert len(records) == 11
    assert records[0].source.startswith("intel-scan:")
    assert records[0].schema_version == "v1"
    assert records[0].payload["signal_id"] == "SIG-01"
    assert records[0].payload["score"] == 0.875


def test_run_scan_report_shape():
    report = run_scan()
    assert report["brief"]["scanned"] == 14
    assert report["coverage"]["kinds_covered"] == 6
    assert len(report["routed_ids"]) == 11
    assert report["deep_dive_beacon_ai"]["signals"] == 2
