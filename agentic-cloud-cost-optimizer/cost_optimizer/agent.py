"""Agentic cloud-cost optimiser: an MCP-style tool registry plus a planner.

The agent's tools are local functions registered with required scopes
(MCP-style). A call is allowed only when the caller holds every required
scope; deny-by-default, and every decision is written to an audit log.
The planner runs the tools in order — ingest, anomaly scan, utilisation
scan, chargeback, forecast, runbook retrieval — and turns the evidence
into prioritised recommendations with estimated savings.
"""

from __future__ import annotations

from . import anomaly as anomaly_mod
from . import billing as billing_mod
from . import chargeback as chargeback_mod
from . import forecast as forecast_mod
from . import runbooks as runbooks_mod
from . import telemetry as telemetry_mod

# Savings assumptions, stated plainly so a reviewer can challenge them:
# rightsizing an underutilised resource recovers half its window cost;
# retiring an idle resource recovers all of it.
RIGHTSIZE_RECOVERY = 0.5


class ToolRegistry:
    """Register tools with required scopes; deny-by-default with an audit log."""

    def __init__(self):
        self._tools = {}
        self.audit_log = []

    def register(self, name, func, scopes):
        self._tools[name] = {"func": func, "scopes": tuple(scopes)}

    def call(self, name, caller_scopes, **kwargs):
        tool = self._tools.get(name)
        if tool is None:
            self.audit_log.append({"tool": name, "allowed": False, "reason": "unknown tool"})
            raise KeyError("unknown tool: " + name)
        missing = [scope for scope in tool["scopes"] if scope not in caller_scopes]
        if missing:
            self.audit_log.append(
                {"tool": name, "allowed": False, "reason": "missing scopes", "missing": missing})
            raise PermissionError("missing scopes for " + name + ": " + ", ".join(missing))
        self.audit_log.append({"tool": name, "allowed": True})
        return tool["func"](**kwargs)


class OptimizerAgent:
    """Plans a cost-optimisation pass over billing rows and telemetry samples."""

    def __init__(self, scopes=("billing:read", "telemetry:read", "runbooks:read")):
        self.scopes = tuple(scopes)
        self.registry = ToolRegistry()
        self.registry.register("scan_anomalies", self._scan_anomalies, ["billing:read"])
        self.registry.register("scan_utilisation", self._scan_utilisation, ["telemetry:read"])
        self.registry.register("build_chargeback", self._build_chargeback, ["billing:read"])
        self.registry.register("forecast_spend", self._forecast_spend, ["billing:read"])
        self.registry.register("retrieve_runbooks", runbooks_mod.retrieve, ["runbooks:read"])

    # -- tool implementations (each takes plain data, returns plain data) --
    def _scan_anomalies(self, rows, service=None):
        series = billing_mod.daily_totals(rows, service=service)
        return anomaly_mod.detect_anomalies(series)

    def _scan_utilisation(self, samples):
        return telemetry_mod.find_underutilised(samples)

    def _build_chargeback(self, rows):
        return chargeback_mod.allocate(rows)

    def _forecast_spend(self, rows, days_ahead=30):
        series = billing_mod.daily_totals(rows)
        if len(series) < 2:
            return {"daily_forecast_usd": [], "monthly_run_rate_usd": 0.0,
                    "trend_per_day_usd": 0.0, "band_usd": 0.0}
        return forecast_mod.forecast(series, days_ahead=days_ahead)

    # -- planner --
    def plan(self, rows, samples, monthly_budget_usd=None):
        """Run the tool chain and return recommendations, sorted by savings."""
        ingest = billing_mod.ingest(rows)
        clean_rows = ingest["accepted"]
        anomalies = self.registry.call(
            "scan_anomalies", self.scopes, rows=clean_rows)
        underused = self.registry.call(
            "scan_utilisation", self.scopes, samples=samples)
        chargeback = self.registry.call(
            "build_chargeback", self.scopes, rows=clean_rows)
        projection = self.registry.call(
            "forecast_spend", self.scopes, rows=clean_rows)

        cost_by_resource = {}
        for row in clean_rows:
            cost_by_resource[row["resource_id"]] = (
                cost_by_resource.get(row["resource_id"], 0.0) + row["cost_usd"])

        recommendations = []
        for item in anomalies:
            book = self.registry.call(
                "retrieve_runbooks", self.scopes,
                query="cost spike anomaly investigation", top_n=1)
            recommendations.append({
                "title": "Investigate cost spike in {service} on {date}".format(
                    service=self._spike_service(clean_rows, item["date"]),
                    date=item["date"]),
                "evidence": "Spend ${actual} vs ${expected} expected "
                            "({ratio}x baseline, {severity} severity).".format(
                                actual=item["actual_usd"],
                                expected=item["expected_usd"],
                                ratio=item["ratio"], severity=item["severity"]),
                "estimated_monthly_savings_usd": 0.0,
                "exposure_usd": item["excess_usd"],
                "runbook_id": book[0]["id"] if book else None,
                "risk": "low — investigate before changing anything",
            })
        for item in underused:
            resource_cost = cost_by_resource.get(item["resource_id"], 0.0)
            book = self.registry.call(
                "retrieve_runbooks", self.scopes,
                query="rightsize underutilised cpu memory instance", top_n=1)
            recommendations.append({
                "title": "Rightsize " + item["resource_id"],
                "evidence": "Averages {cpu}% CPU and {mem}% memory over "
                            "{n} samples.".format(
                                cpu=item["avg_cpu_pct"], mem=item["avg_mem_pct"],
                                n=item["samples"]),
                "estimated_monthly_savings_usd": round(resource_cost * RIGHTSIZE_RECOVERY, 2),
                "exposure_usd": round(resource_cost, 2),
                "runbook_id": book[0]["id"] if book else None,
                "risk": "medium — step down one size, watch latency 48h",
            })
        if chargeback["untagged_share"] > 0.02:
            book = self.registry.call(
                "retrieve_runbooks", self.scopes,
                query="tagging chargeback allocation untagged", top_n=1)
            recommendations.append({
                "title": "Fix tagging hygiene for chargeback",
                "evidence": "{share}% of spend ({usd}) is untagged across "
                            "{n} rows.".format(
                                share=round(chargeback["untagged_share"] * 100, 1),
                                usd=chargeback["untagged_usd"],
                                n=chargeback["untagged_rows"]),
                "estimated_monthly_savings_usd": 0.0,
                "exposure_usd": chargeback["untagged_usd"],
                "runbook_id": book[0]["id"] if book else None,
                "risk": "low — process fix, no service change",
            })
        if monthly_budget_usd is not None and (
                projection["monthly_run_rate_usd"] > monthly_budget_usd):
            book = self.registry.call(
                "retrieve_runbooks", self.scopes,
                query="commitment savings plan steady baseline forecast", top_n=1)
            recommendations.append({
                "title": "Cover the steady baseline with a commitment",
                "evidence": "Forecast run rate ${rate} exceeds the ${budget} "
                            "monthly budget.".format(
                                rate=projection["monthly_run_rate_usd"],
                                budget=monthly_budget_usd),
                "estimated_monthly_savings_usd": round(
                    projection["monthly_run_rate_usd"] * 0.10, 2),
                "exposure_usd": round(
                    projection["monthly_run_rate_usd"] - monthly_budget_usd, 2),
                "runbook_id": book[0]["id"] if book else None,
                "risk": "medium — commitment locks the baseline, not the peak",
            })

        recommendations.sort(key=lambda rec: rec["estimated_monthly_savings_usd"],
                             reverse=True)
        return {
            "ingest": {key: ingest[key] for key in
                       ("accepted_count", "quarantined_count", "quarantine_rate", "flagged")},
            "anomalies": anomalies,
            "underutilised": underused,
            "chargeback": {key: chargeback[key] for key in
                           ("by_team", "untagged_usd", "untagged_rows",
                            "total_usd", "untagged_share")},
            "forecast": projection,
            "recommendations": recommendations,
            "total_estimated_monthly_savings_usd": round(
                sum(rec["estimated_monthly_savings_usd"] for rec in recommendations), 2),
            "audit_log": self.registry.audit_log,
        }

    @staticmethod
    def _spike_service(rows, date):
        """The service with the highest spend on the spiking day."""
        totals = {}
        for row in rows:
            if row["date"] == date:
                totals[row["service"]] = totals.get(row["service"], 0.0) + row["cost_usd"]
        if not totals:
            return "unknown"
        return max(totals, key=totals.get)
