"""Metric registry: metrics defined once, used everywhere.

Mirrors the Databricks Unity Catalog metrics layer: a metric is defined a
single time (name, formula, grain, owner, source tables) and every consumer
— a dashboard, an experiment readout, or an AI-generated answer — resolves
the same definition. Two definitions with the same name but different
formulas are a conflict and must be caught before anything ships.
"""

from __future__ import annotations

from dataclasses import dataclass, field


VALID_GRAINS = {"day", "week", "month", "quarter", "row", "customer", "order"}


@dataclass
class Metric:
    name: str
    formula: str
    grain: str
    owner: str
    source_tables: list
    certified: bool = False
    description: str = ""


class MetricRegistry:
    """A registry of named metrics with conflict detection."""

    def __init__(self):
        self._metrics = {}

    def register(self, metric):
        """Register a metric. Raises ValueError on bad grain, missing owner,
        or a conflicting redefinition of an existing name."""
        if metric.grain not in VALID_GRAINS:
            raise ValueError(
                "grain %r is not one of %s" % (metric.grain, sorted(VALID_GRAINS))
            )
        if not metric.owner:
            raise ValueError("metric %r needs an owner" % metric.name)
        if not metric.source_tables:
            raise ValueError("metric %r needs at least one source table" % metric.name)
        existing = self._metrics.get(metric.name)
        if existing is not None:
            if existing.formula != metric.formula or existing.grain != metric.grain:
                raise ValueError(
                    "conflicting definition for metric %r: %r vs %r"
                    % (metric.name, existing.formula, metric.formula)
                )
            return existing
        self._metrics[metric.name] = metric
        return metric

    def resolve(self, name, context="dashboard"):
        """Resolve one metric by name for a given consumer context.

        Every context gets the same definition — that is the point. Raises
        KeyError for an unknown metric.
        """
        metric = self._metrics[name]  # KeyError if unknown
        return {
            "name": metric.name,
            "formula": metric.formula,
            "grain": metric.grain,
            "owner": metric.owner,
            "certified": metric.certified,
            "context": context,
        }

    def certified(self):
        """Metrics approved for use in dashboards and AI answers."""
        return [m for m in self._metrics.values() if m.certified]

    def uncertified(self):
        return [m for m in self._metrics.values() if not m.certified]

    def by_owner(self, owner):
        return [m for m in self._metrics.values() if m.owner == owner]

    def check(self):
        """Registry health: every metric has an owner, a grain and a source.

        Returns a list of problem strings; empty means healthy.
        """
        problems = []
        for metric in self._metrics.values():
            if not metric.owner:
                problems.append("metric %s has no owner" % metric.name)
            if metric.grain not in VALID_GRAINS:
                problems.append("metric %s has bad grain %s" % (metric.name, metric.grain))
            if not metric.source_tables:
                problems.append("metric %s has no source table" % metric.name)
        return problems

    def __len__(self):
        return len(self._metrics)
