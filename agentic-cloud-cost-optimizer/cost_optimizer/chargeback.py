"""Tag validation and chargeback allocation by team."""

from __future__ import annotations

REQUIRED_TAGS = ("team", "cost-center", "environment")


def validate_tags(tags):
    """Required cost tags missing from a tag dict (empty = fully tagged)."""
    tags = tags or {}
    return [tag for tag in REQUIRED_TAGS if not tags.get(tag)]


def allocate(rows):
    """Allocate accepted billing rows to teams for chargeback.

    Rows missing any required tag land in the untagged bucket with the
    reason recorded, so untagged spend is visible instead of silently
    assigned to a team.
    """
    by_team, untagged = {}, []
    for row in rows:
        missing = validate_tags(row.get("tags"))
        if missing:
            untagged.append({"row": row, "missing_tags": missing})
            continue
        by_team[row["team"]] = by_team.get(row["team"], 0.0) + row["cost_usd"]
    total = round(sum(row["cost_usd"] for row in rows), 2)
    untagged_usd = round(sum(item["row"]["cost_usd"] for item in untagged), 2)
    return {
        "by_team": {team: round(cost, 2) for team, cost in sorted(by_team.items())},
        "untagged_usd": untagged_usd,
        "untagged_rows": len(untagged),
        "untagged_detail": untagged,
        "total_usd": total,
        "untagged_share": round(untagged_usd / total, 4) if total else 0.0,
    }
