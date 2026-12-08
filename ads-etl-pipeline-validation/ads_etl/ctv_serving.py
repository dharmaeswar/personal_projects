"""Relationship-graph serving for CTV campaign data.

Models the knowledge-graph side of a CTV ad platform: a batch job builds
a household <-> campaign <-> creative graph from the cleansed impression
layer, and a serving layer answers relationship-heavy lookups the way an
API would — which campaigns a household has seen, which households a
campaign reached, and which campaigns have the widest reach. The graph is
versioned on every batch refresh, so a serving read always names the
graph version it came from.

Everything runs on plain Python + the standard library. No graph
database, cache, or API server is involved, and nothing here claims a
production run. The batch build is a GROUP BY over the impression layer;
each serving lookup is the same join a Spark SQL or warehouse query
would run, answered here from the in-memory adjacency lists.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ctv_attribution import CTVImpression


@dataclass
class HouseholdGraph:
    """Versioned adjacency lists built by one batch refresh."""

    version: int = 0
    # household_id -> {campaign_id: impression count}
    household_to_campaigns: dict[str, dict[str, int]] = field(default_factory=dict)
    # campaign_id -> {household_id: impression count}
    campaign_to_households: dict[str, dict[str, int]] = field(default_factory=dict)
    # creative_id -> set of campaign_ids it ran under
    creative_to_campaigns: dict[str, set[str]] = field(default_factory=dict)
    # campaign_id -> set of creative_ids that ran under it
    campaign_to_creatives: dict[str, set[str]] = field(default_factory=dict)
    impressions_indexed: int = 0


def build_graph(
    impressions: list[CTVImpression], version: int = 1
) -> HouseholdGraph:
    """Batch-build the graph from cleansed impressions (one version per build)."""
    graph = HouseholdGraph(version=version)
    for imp in impressions:
        graph.impressions_indexed += 1
        graph.household_to_campaigns.setdefault(imp.household_id, {})
        graph.household_to_campaigns[imp.household_id][imp.campaign_id] = (
            graph.household_to_campaigns[imp.household_id].get(imp.campaign_id, 0) + 1
        )
        graph.campaign_to_households.setdefault(imp.campaign_id, {})
        graph.campaign_to_households[imp.campaign_id][imp.household_id] = (
            graph.campaign_to_households[imp.campaign_id].get(imp.household_id, 0) + 1
        )
        graph.creative_to_campaigns.setdefault(imp.creative_id, set()).add(
            imp.campaign_id
        )
        graph.campaign_to_creatives.setdefault(imp.campaign_id, set()).add(
            imp.creative_id
        )
    return graph


def refresh_graph(
    graph: HouseholdGraph, impressions: list[CTVImpression]
) -> HouseholdGraph:
    """Rebuild the graph from a fresh impression batch, bumping the version."""
    return build_graph(impressions, version=graph.version + 1)


def campaigns_for_household(
    graph: HouseholdGraph, household_id: str
) -> list[tuple[str, int]]:
    """Campaigns a household has seen, with impression counts (most first).

    Raises KeyError for an unknown household, so a serving caller can tell
    "no such household" apart from "household with no campaigns".
    """
    if household_id not in graph.household_to_campaigns:
        raise KeyError(f"unknown household_id: {household_id}")
    counts = graph.household_to_campaigns[household_id]
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def households_for_campaign(
    graph: HouseholdGraph, campaign_id: str
) -> list[tuple[str, int]]:
    """Households a campaign reached, with impression counts (most first).

    Raises KeyError for an unknown campaign.
    """
    if campaign_id not in graph.campaign_to_households:
        raise KeyError(f"unknown campaign_id: {campaign_id}")
    counts = graph.campaign_to_households[campaign_id]
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def creatives_for_campaign(graph: HouseholdGraph, campaign_id: str) -> list[str]:
    """Creative IDs that ran under a campaign, sorted. KeyError if unknown."""
    if campaign_id not in graph.campaign_to_creatives:
        raise KeyError(f"unknown campaign_id: {campaign_id}")
    return sorted(graph.campaign_to_creatives[campaign_id])


def campaigns_for_creative(graph: HouseholdGraph, creative_id: str) -> list[str]:
    """Campaign IDs a creative ran under, sorted. KeyError if unknown."""
    if creative_id not in graph.creative_to_campaigns:
        raise KeyError(f"unknown creative_id: {creative_id}")
    return sorted(graph.creative_to_campaigns[creative_id])


def top_campaigns_by_reach(graph: HouseholdGraph, n: int = 5) -> list[dict]:
    """Campaigns ranked by distinct households reached (reach, then impressions)."""
    ranked = []
    for campaign_id, households in graph.campaign_to_households.items():
        ranked.append(
            {
                "campaign_id": campaign_id,
                "households_reached": len(households),
                "impressions": sum(households.values()),
                "creatives": len(graph.campaign_to_creatives.get(campaign_id, ())),
            }
        )
    ranked.sort(key=lambda r: (-r["households_reached"], -r["impressions"], r["campaign_id"]))
    if n <= 0:
        raise ValueError("n must be positive")
    return ranked[:n]


def graph_stats(graph: HouseholdGraph) -> dict:
    """Summary counts for one graph version (monitoring / data-quality check)."""
    return {
        "version": graph.version,
        "impressions_indexed": graph.impressions_indexed,
        "households": len(graph.household_to_campaigns),
        "campaigns": len(graph.campaign_to_households),
        "creatives": len(graph.creative_to_campaigns),
    }
