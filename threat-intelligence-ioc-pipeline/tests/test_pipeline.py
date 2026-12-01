"""Tests for ingestion, correlation, store queries and the report."""

from threat_intel import correlate, normalize, report, store


def test_full_build_counts():
    conn, summary = correlate.build()
    # 15 feed records total; 1 invalid ("BAD VALUE !!") is quarantined.
    assert summary["ingested_records"] == 14
    assert summary["quarantined_records"] == 1
    # 14 sightings collapse to 10 unique indicators (4 appear in 2 feeds).
    assert summary["indicators"] == 10
    assert summary["sightings"] == 14
    assert summary["quarantined"] == 1
    # 4 indicators appear in 2 feeds each.
    assert summary["corroborated_indicators"] == 4


def test_dedupe_and_corrobation_boost():
    conn, _ = correlate.build()
    fp = normalize.fingerprint("185.220.101.47", "ipv4")
    item = store.get_indicator(conn, fp)
    assert item["feed_count"] == 2
    # Highest feed confidence 78 + 8 corroboration bonus = 86.
    assert item["confidence"] == 86
    assert item["first_seen"] == "2026-11-19"
    assert {s["feed_id"] for s in item["sightings"]} == {"open-source-feed", "commercial-feed"}
    assert {t["technique_id"] for t in item["ttps"]} == {"T1071.001", "T1027"}


def test_single_feed_indicator_unboosted():
    conn, _ = correlate.build()
    fp = normalize.fingerprint("192.0.2.146", "ipv4")
    item = store.get_indicator(conn, fp)
    assert item["feed_count"] == 1
    assert item["confidence"] == 55
    assert item["campaign"] is None


def test_quarantine_records_reason():
    conn, _ = correlate.build()
    rows = conn.execute("SELECT raw_value, reason FROM quarantine").fetchall()
    assert len(rows) == 1
    assert rows[0]["raw_value"] == "BAD VALUE !!"
    assert "IPv4" in rows[0]["reason"]


def test_list_filters():
    conn, _ = correlate.build()
    assert len(store.list_indicators(conn, kind="ipv4")) == 4
    assert len(store.list_indicators(conn, kind="domain")) == 2
    assert len(store.list_indicators(conn, min_confidence=80)) == 3
    assert len(store.list_indicators(conn, campaign="synthetic-campaign-boreal")) == 4
    assert store.list_indicators(conn, kind="nope") == []


def test_campaigns_grouped():
    conn, _ = correlate.build()
    campaigns = {c["campaign"]: c for c in store.list_campaigns(conn)}
    assert set(campaigns) == {"synthetic-campaign-aurora", "synthetic-campaign-boreal"}
    assert campaigns["synthetic-campaign-aurora"]["indicator_count"] == 4
    assert campaigns["synthetic-campaign-boreal"]["indicator_count"] == 4


def test_unknown_indicator_returns_none():
    conn, _ = correlate.build()
    assert store.get_indicator(conn, "0" * 64) is None


def test_report_summary():
    conn, _ = correlate.build()
    summary = report.analyst_summary(conn)
    assert summary["indicators"] == 10
    assert len(summary["campaigns"]) == 2
    assert len(summary["high_confidence_indicators"]) == 4
    assert len(summary["quarantine"]) == 1
    text = report.render_text(summary)
    assert "synthetic-campaign-aurora" in text
    assert "Quarantined" in text
