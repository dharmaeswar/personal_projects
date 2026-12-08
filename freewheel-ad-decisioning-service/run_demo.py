"""Seeded demo: 200 synthetic ad requests against 3 synthetic campaigns.

Run:  python run_demo.py
Writes: outputs/decision_summary.json and outputs/decisions.jsonl
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from ad_decisioning import AdRequest, Creative, DecisionService, LineItem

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


if __name__ == "__main__":
    main()
