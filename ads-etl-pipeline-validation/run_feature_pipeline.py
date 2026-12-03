"""Demo the ML-serving path: offline features -> online store -> skew gate.

Usage: python run_feature_pipeline.py
Builds point-in-time feature vectors for all 30 ads from the seeded
clean events at a fixed cutoff, loads them into the online feature
store, serves them back, runs the training/serving skew gate, then
shows the gate catching a real drift: one ad gains a late event after
the cutoff, so its served vector no longer matches the offline one.
Finally it measures serving latency and prints a report. Also writes
feature_report.txt in the project root.

All data is synthetic and seeded (see ads_etl/data.py).
"""

from __future__ import annotations

from pathlib import Path

from ads_etl.data import generate_events, generate_ads, generate_campaigns
from ads_etl.features import (
    OnlineFeatureStore,
    check_training_serving_skew,
    compute_all_features,
    measure_serving_latency,
)

CUTOFF = "2026-11-16T23:59:59"
LATER = "2026-11-17T12:00:00"


def main() -> None:
    campaigns = generate_campaigns()
    ads = generate_ads(campaigns)
    clean, _bad, _all = generate_events(campaigns, ads)

    offline = compute_all_features(clean, CUTOFF)
    store = OnlineFeatureStore(max_age_seconds=3600)
    for ad_id, feats in offline.items():
        store.put(ad_id, feats, CUTOFF)

    # Scenario 1: serve exactly what was trained on — the gate must pass.
    served_ok = 0
    skew_failures_1 = 0
    for ad_id, feats in offline.items():
        served, fresh = store.get(ad_id, CUTOFF)
        assert served is not None and fresh
        result = check_training_serving_skew(feats, served)
        if result["pass"]:
            served_ok += 1
        else:
            skew_failures_1 += 1

    # Scenario 2: one ad gains a late event after the cutoff. The online
    # store is refreshed for that ad only; the offline vector is stale,
    # so the skew gate must catch it.
    drift_ad = sorted(offline)[0]
    late_event = dict(clean[0])
    late_event["ad_id"] = drift_ad
    late_event["event_id"] = "E-DRIFT-1"
    late_event["event_ts"] = "2026-11-17T09:00:00"
    late_event["impressions"] = 500
    late_event["clicks"] = 25
    late_event["spend_usd"] = 37.50
    refreshed = compute_all_features(clean + [late_event], LATER)[drift_ad]
    store.put(drift_ad, refreshed, LATER)
    served2, fresh2 = store.get(drift_ad, LATER)
    assert served2 is not None and fresh2
    skew2 = check_training_serving_skew(offline[drift_ad], served2)

    latency = measure_serving_latency(
        store, sorted(offline), CUTOFF, rounds=200
    )
    evicted = store.evict_stale("2026-11-17T01:00:00")

    lines = [
        "Ads ML feature-serving report",
        f"Cutoff (as_of): {CUTOFF}",
        f"Ads served: {len(offline)} (clean events: {len(clean)})",
        f"Scenario 1 — serve what was trained on: {served_ok}/{len(offline)} "
        f"ads pass the skew gate, {skew_failures_1} failures",
        f"Scenario 2 — drifted ad {drift_ad}: skew gate "
        f"{'PASS' if skew2['pass'] else 'FAIL (caught as designed)'}; "
        f"mismatches: {skew2['mismatches']}",
        f"Serving latency over {latency['n']} fetches: p50 {latency['p50_ms']} ms, "
        f"p95 {latency['p95_ms']} ms, p99 {latency['p99_ms']} ms, "
        f"max {latency['max_ms']} ms",
        f"Store stats: {store.stats()}",
        f"Stale entries evicted at 2026-11-17T01:00:00: {len(evicted)} "
        f"(entries loaded at the cutoff are 1h old, max age 3600s)",
        "Honest limits: in-memory store; latency is in-process lookup cost, "
        "not network serving. No Kafka/Flink or real online store is used.",
    ]
    report = "\n".join(lines) + "\n"
    print(report, end="")
    Path(__file__).resolve().parent.joinpath("feature_report.txt").write_text(
        report
    )


if __name__ == "__main__":
    main()
