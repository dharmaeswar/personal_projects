"""Data quality, lineage, and observability for the MarTech platform.

Quality mirrors a Great Expectations-style suite: not-null, valid values,
ranges, referential integrity against the campaign dimension, and
freshness / completeness SLIs. Bad rows are quarantined with a reason,
never dropped silently. Lineage maps every silver row to its bronze
event and every gold aggregate to the silver rows that fed it.
"""
from __future__ import annotations

from .events import CAMPAIGNS, validate_event


def run_quality_checks(events: list[dict]) -> dict:
    """Run the suite over a batch; return counts, quarantined rows, and SLIs."""
    quarantined: list[dict] = []
    clean: list[dict] = []
    for event in events:
        errors = validate_event(event)
        if errors:
            quarantined.append({**event, "quarantine_reason": "; ".join(errors)})
        else:
            clean.append(event)
    total = len(events)
    return {
        "total": total,
        "clean": len(clean),
        "quarantined": len(quarantined),
        "quarantined_rows": quarantined,
        "clean_rows": clean,
        # SLIs: completeness = share of rows that pass; freshness is
        # reported by the runner from the newest event_time.
        "completeness": round(len(clean) / total, 4) if total else 1.0,
    }


class Lineage:
    """bronze event_id -> silver row -> gold aggregate, plus dataset owners."""

    def __init__(self):
        self._silver_to_bronze: dict[str, str] = {}
        self._gold_to_silver: dict[str, list[str]] = {}
        self.datasets = {
            "bronze.marketing_events": "martech-platform",
            "silver.marketing_events_clean": "martech-platform",
            "gold.hourly_campaign_channel": "martech-analytics",
            "bigtable.user_profiles": "martech-platform",
        }

    def record_silver(self, bronze_event_id: str, silver_event_id: str) -> None:
        self._silver_to_bronze[silver_event_id] = bronze_event_id

    def record_gold(self, gold_key: str, silver_event_ids: list[str]) -> None:
        self._gold_to_silver[gold_key] = list(silver_event_ids)

    def bronze_for(self, silver_event_id: str) -> str | None:
        return self._silver_to_bronze.get(silver_event_id)

    def silver_for_gold(self, gold_key: str) -> list[str]:
        return list(self._gold_to_silver.get(gold_key, []))

    def owner(self, dataset: str) -> str | None:
        return self.datasets.get(dataset)


class Observability:
    """Stage counters, watermark-lag gauge, and alert rules (Cloud Monitoring
    equivalents)."""

    def __init__(self):
        self.counters: dict[str, int] = {}
        self.gauges: dict[str, float] = {}
        self.alerts: list[dict] = []

    def inc(self, name: str, amount: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + amount

    def set_gauge(self, name: str, value: float) -> None:
        self.gauges[name] = value

    def check_alerts(self, rules: dict[str, float]) -> list[dict]:
        """rules: gauge name -> threshold; an alert fires when exceeded."""
        self.alerts = [
            {"gauge": name, "value": self.gauges.get(name, 0.0), "threshold": threshold}
            for name, threshold in rules.items()
            if self.gauges.get(name, 0.0) > threshold
        ]
        return self.alerts
