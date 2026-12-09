"""Seeded demo: 200 synthetic ad requests against 3 synthetic campaigns.

Run:  python run_demo.py
Writes: outputs/decision_summary.json and outputs/decisions.jsonl
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from ad_decisioning import AdRequest, Creative, DecisionService, LineItem
from ad_decisioning.measurement import (
    ConsentRecord, ConversionEvent, LatencyMonitor, MeasurementStore,
    export_audience_segment)

SEED = 42
N_REQUESTS = 200
DEVICES = ["ctv", "ctv", "ctv", "mobile", "desktop"]
GENRES = ["sports", "news", "drama", "kids"]
GEOS = ["US", "US", "US", "CA"]


def seeded_line_items() -> list[LineItem]:
    return [
        LineItem(
            line_item_id="LI-AUTO-1",
            campaign_id="C-AUTO",
            name="Auto launch — CTV sports",
            cpm_bid=32.0,
            daily_budget=500.0,
            devices=frozenset({"ctv"}),
            genres=frozenset({"sports", "news"}),
            geos=frozenset({"US"}),
            daypart_start=17,
            daypart_end=23,
            frequency_cap=3,
            creative=Creative("CR-A1", "Auto 30s spot", 30),
        ),
        LineItem(
            line_item_id="LI-RETAIL-1",
            campaign_id="C-RETAIL",
            name="Retail — all screens, daytime",
            cpm_bid=18.0,
            daily_budget=300.0,
            devices=frozenset({"ctv", "mobile", "desktop"}),
            genres=frozenset({"sports", "news", "drama", "kids"}),
            geos=frozenset({"US", "CA"}),
            daypart_start=6,
            daypart_end=22,
            frequency_cap=2,
            creative=Creative("CR-R1", "Retail 15s spot", 15),
        ),
        LineItem(
            line_item_id="LI-TRAVEL-1",
            campaign_id="C-TRAVEL",
            name="Travel — evening drama and kids",
            cpm_bid=24.0,
            daily_budget=200.0,
            devices=frozenset({"ctv", "mobile"}),
            genres=frozenset({"drama", "kids"}),
            geos=frozenset({"US"}),
            daypart_start=18,
            daypart_end=24,
            frequency_cap=3,
            creative=Creative("CR-T1", "Travel 30s spot", 30),
        ),
    ]


def seeded_requests(rng: random.Random, n: int = N_REQUESTS) -> list[AdRequest]:
    requests = []
    for i in range(n):
        requests.append(
            AdRequest(
                request_id=f"R-{i + 1:04d}",
                user_id=f"U-{rng.randint(1, 40):03d}",
                device=rng.choice(DEVICES),
                geo=rng.choice(GEOS),
                genre=rng.choice(GENRES),
                hour=rng.randint(0, 23),
            )
        )
    return requests


def main() -> None:
    rng = random.Random(SEED)
    out_dir = Path(__file__).parent / "outputs"
    out_dir.mkdir(exist_ok=True)
    service = DecisionService(seeded_line_items(), log_path=out_dir / "decisions.jsonl")
    for request in seeded_requests(rng):
        # Elapsed fraction of the day follows the request hour.
        service.decide(request, elapsed_fraction=(request.hour + 1) / 24.0)
    summary = service.summary()
    (out_dir / "decision_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(f"Requests: {summary['requests']}")
    print(f"Filled:   {summary['filled']}  Unfilled: {summary['unfilled']}")
    print(f"Fill rate: {summary['fill_rate']:.1%}")
    print(f"Spend:    ${summary['spend']:.2f}")
    print(f"Wins by campaign: {summary['wins_by_campaign']}")
    print(f"Spend by line item: {summary['spend_by_line_item']}")
    print("Wrote outputs/decision_summary.json and outputs/decisions.jsonl")

    # Measurement + privacy: 40 synthetic users, consent-gated events.
    store = MeasurementStore()
    monitor = LatencyMonitor()
    for u in range(1, 41):
        region = "EU" if u % 5 == 0 else ("US-CA" if u % 4 == 0 else "US")
        store.set_consent(ConsentRecord(
            f"U-{u:03d}", region,
            measurement_consented=(u % 3 != 0),  # every 3rd user opted out
            sharing_consented=(u % 3 != 0 and u % 5 != 0)))
    base_ts = 1_700_000_000
    for i, decision in enumerate(service.decisions[:60]):
        if decision.campaign_id is None:
            continue
        monitor.observe(8 + (i % 12), error=(i % 200 == 199))
        user = f"U-{(i % 40) + 1:03d}"
        store.record_event(ConversionEvent(
            f"ev-{i}", user, decision.campaign_id, "impression",
            base_ts + i * 60))
        if i % 4 == 0:
            store.record_event(ConversionEvent(
                f"ev-{i}-c", user, decision.campaign_id, "click",
                base_ts + i * 60 + 5))
        if i % 10 == 0:
            store.record_event(ConversionEvent(
                f"ev-{i}-v", user, decision.campaign_id, "conversion",
                base_ts + i * 60 + 10, value=29.99))
    measured = store.measure(service.decisions)
    for campaign_id, m in sorted(measured.items()):
        print(f"measurement {campaign_id}: {m.impressions} impressions, "
              f"{m.clicks} clicks, {m.conversions} conversions, "
              f"CTR {m.ctr}, spend ${m.spend}")
    print(f"excluded (no consent): {len(store.excluded)} events")
    segment = export_audience_segment(
        store, "C-AUTO", [f"U-{u:03d}" for u in range(1, 41)], b"demo-secret")
    print(f"audience export C-AUTO: {segment['payload']['count']} users, "
          f"{segment['excluded']} excluded by consent")
    print(f"latency p50 {monitor.p50_ms()} ms, p95 {monitor.p95_ms()} ms, "
          f"error rate {monitor.error_rate:.3f}, alerts {monitor.alerts()}")


if __name__ == "__main__":
    main()
