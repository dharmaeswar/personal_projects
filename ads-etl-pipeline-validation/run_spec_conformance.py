"""Seeded QA run: check 10 served ad responses against the delivery spec.

Two responses are valid; the other eight each break exactly one rule, so
the report shows every SPEC rule failing once. Writes
spec_conformance_report.txt in the project root.
"""

from ads_etl.spec_conformance import check_batch, render_report


def seeded_responses():
    valid_video = {
        "ad_id": "ad-001",
        "campaign_id": "camp-01",
        "creative_id": "cr-01",
        "format": "video",
        "duration_sec": 30,
        "tracking_urls": ["https://track.example.com/imp"],
        "daily_budget_usd": 500.00,
        "bid_cpc_usd": 2.50,
        "targeting": {"geo": "US-NY", "device": "ctv"},
        "frequency_cap": 3,
    }
    valid_display = dict(
        valid_video,
        ad_id="ad-002",
        creative_id="cr-02",
        format="display",
        duration_sec=0,
    )
    broken = [
        dict(valid_video, ad_id="ad-003", creative_id=None),  # SPEC-01
        dict(valid_video, ad_id="ad-004", format="audio"),  # SPEC-02
        dict(valid_video, ad_id="ad-005", duration_sec=150),  # SPEC-03
        dict(valid_video, ad_id="ad-006",
             tracking_urls=["ftp://track.example.com/imp"]),  # SPEC-04
        dict(valid_video, ad_id="ad-007", bid_cpc_usd=75.00),  # SPEC-05
        dict(valid_video, ad_id="ad-008", targeting={}),  # SPEC-06
        dict(valid_video, ad_id="ad-009", frequency_cap=0),  # SPEC-07
        dict(valid_video, ad_id="ad-010", campaign_id=""),  # SPEC-08
    ]
    return [valid_video, valid_display] + broken


def main():
    summary = check_batch(seeded_responses())
    report = render_report(summary)
    with open("spec_conformance_report.txt", "w", encoding="utf-8") as fh:
        fh.write(report)
    print(report)
    print("Wrote spec_conformance_report.txt")


if __name__ == "__main__":
    main()
