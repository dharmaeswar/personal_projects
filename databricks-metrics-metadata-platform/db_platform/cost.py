"""Cost observability: DBU spend by workspace, cluster and job, with budget
alerts and idle-cluster detection.

Mirrors Databricks cost management: every job run records the DBUs it
burned and the dollars they cost, so the platform team can see which
workspace, cluster or job is spending, flag anything over budget, and
spot clusters that burn money while doing nothing.
"""

from __future__ import annotations

from collections import defaultdict


class CostObservability:
    """DBU / dollar usage records with rollups, budgets and idle checks."""

    def __init__(self):
        self._records = []

    def record(self, workspace, cluster, job, dbus, cost_usd, queries=0):
        """One usage record. dbus and cost must be non-negative."""
        if dbus < 0 or cost_usd < 0:
            raise ValueError("dbus and cost must be non-negative")
        self._records.append(
            {
                "workspace": workspace,
                "cluster": cluster,
                "job": job,
                "dbus": float(dbus),
                "cost_usd": float(cost_usd),
                "queries": int(queries),
            }
        )

    def total_cost(self):
        return round(sum(r["cost_usd"] for r in self._records), 2)

    def total_dbus(self):
        return round(sum(r["dbus"] for r in self._records), 2)

    def by_workspace(self):
        totals = defaultdict(float)
        for r in self._records:
            totals[r["workspace"]] += r["cost_usd"]
        return {k: round(v, 2) for k, v in sorted(totals.items())}

    def by_cluster(self):
        totals = defaultdict(float)
        for r in self._records:
            totals[r["cluster"]] += r["cost_usd"]
        return {k: round(v, 2) for k, v in sorted(totals.items())}

    def top_spenders(self, n=3):
        """Top n jobs by cost, most expensive first."""
        by_job = defaultdict(float)
        for r in self._records:
            by_job[r["job"]] += r["cost_usd"]
        ranked = sorted(by_job.items(), key=lambda kv: -kv[1])
        return [(job, round(cost, 2)) for job, cost in ranked[:n]]

    def budget_check(self, budgets):
        """budgets: {workspace: max_usd}. Returns a list of alert strings
        for workspaces over budget; empty means all inside budget."""
        spent = self.by_workspace()
        alerts = []
        for workspace, limit in budgets.items():
            used = spent.get(workspace, 0.0)
            if used > limit:
                alerts.append(
                    "workspace %s spent $%.2f against a $%.2f budget"
                    % (workspace, used, limit)
                )
        return alerts

    def idle_clusters(self, min_dbus=1.0):
        """Clusters whose total DBUs are at or below min_dbus while still
        appearing in usage records — burning baseline cost for no work."""
        by_cluster = defaultdict(float)
        for r in self._records:
            by_cluster[r["cluster"]] += r["dbus"]
        return sorted(c for c, d in by_cluster.items() if d <= min_dbus)

    def __len__(self):
        return len(self._records)
