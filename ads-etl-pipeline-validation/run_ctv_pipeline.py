"""Run the CTV attribution + graph-serving pipeline end to end and print a report.

Usage: python run_ctv_pipeline.py
"""

from __future__ import annotations

from ads_etl.ctv_attribution import (
    attribute_conversions,
    build_gold_attribution,
    clean_impressions,
    generate_ctv_events,
)
from ads_etl.ctv_serving import (
    build_graph,
    campaigns_for_household,
    graph_stats,
    top_campaigns_by_reach,
)


def main() -> None:
    impressions, conversions = generate_ctv_events()
    clean, quarantined = clean_impressions(impressions)
    attributed, unattributed = attribute_conversions(clean, conversions)
    gold = build_gold_attribution(attributed)
    graph = build_graph(clean)

    print("CTV attribution pipeline (synthetic, seeded)")
    print(f"  impressions in: {len(impressions)}  clean: {len(clean)}  "
          f"quarantined: {len(quarantined)}")
    for row in quarantined:
        print(f"    quarantined {row.event_id}: {row.reason}")
    print(f"  conversions in: {len(conversions)}  attributed: {len(attributed)}  "
          f"unattributed: {len(unattributed)}")
    for att in attributed:
        print(f"    {att.conversion_id} -> {att.campaign_id} "
              f"({att.impression_event_id}, {att.days_to_convert:.1f}d, "
              f"${att.revenue:.0f})")
    for conv in unattributed:
        print(f"    {conv.conversion_id} unattributed (no qualifying impression)")
    print("  gold attribution by campaign:")
    for row in gold:
        print(f"    {row['campaign_id']}: {row['conversions']} conversions, "
              f"${row['revenue']:.2f} revenue, ${row['avg_revenue']:.2f} avg")
    print(f"  graph: {graph_stats(graph)}")
    print(f"  top campaigns by reach: {top_campaigns_by_reach(graph)}")
    print(f"  campaigns seen by household H1: {campaigns_for_household(graph, 'H1')}")


if __name__ == "__main__":
    main()
