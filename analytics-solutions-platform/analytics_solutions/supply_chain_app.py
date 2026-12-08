"""Supply-chain analytics application layer (Hershey Sr Engineer Analytics, Dec 2026).

The data-driven application the JD describes, built on the governed
platform: seeded supply-chain records (planning, manufacturing,
transportation, inventory, procurement, forecasting) become KPI
dashboards and decision-support workflows that a planner can act on.

Everything here is standard-library only and runs without Streamlit:
``build_dashboard`` returns a plain JSON-serialisable spec (KPI cards,
filters, tables, charts) that any front end renders — the Streamlit app
in ``app.py`` renders that same spec. All data is synthetic and seeded
(``random.Random(42)``); no Hershey, customer, or plant data is used and
nothing here ran in production.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field

DOMAINS = ("planning", "manufacturing", "transportation", "inventory",
           "procurement", "forecasting")
PLANTS = ("Dallas", "Hershey", "Memphis", "Stuarts Draft")
SKUS = ("CHOC-BAR-100", "REESE-CUP-200", "KITKAT-4F-300", "TWIZ-STR-400",
        "DOTZ-PRETZ-500", "JOLLY-RANCH-600")


@dataclass
class WeeklyRecord:
    """One SKU / plant / week of supply-chain actuals and forecast."""

    sku: str
    plant: str
    domain: str
    week: int
    forecast_units: int
    actual_units: int
    on_hand_units: int
    ordered_units: int
    shipped_units: int
    on_time_units: int
    lead_time_days: int


def seed_records(n_weeks: int = 12, seed: int = 42) -> list[WeeklyRecord]:
    """Seeded synthetic weekly records across SKUs, plants and domains."""
    rng = random.Random(seed)
    records: list[WeeklyRecord] = []
    for week in range(1, n_weeks + 1):
        for sku in SKUS:
            plant = PLANTS[rng.randrange(len(PLANTS))]
            domain = DOMAINS[rng.randrange(len(DOMAINS))]
            forecast = rng.randint(800, 5200)
            actual = max(0, int(forecast * rng.uniform(0.82, 1.18)))
            ordered = max(0, int(actual * rng.uniform(0.9, 1.05)))
            shipped = min(ordered, int(ordered * rng.uniform(0.85, 1.0)))
            on_time = int(shipped * rng.uniform(0.86, 0.99))
            records.append(WeeklyRecord(
                sku=sku, plant=plant, domain=domain, week=week,
                forecast_units=forecast, actual_units=actual,
                on_hand_units=rng.randint(200, 4200),
                ordered_units=ordered, shipped_units=shipped,
                on_time_units=on_time,
                lead_time_days=rng.randint(2, 14)))
    return records


def forecast_accuracy(records: list[WeeklyRecord]) -> dict:
    """WMAPE forecast accuracy and bias over the records.

    WMAPE = sum(|actual - forecast|) / sum(actual); accuracy = 1 - WMAPE.
    Bias is signed: positive means the forecast ran high.
    """
    if not records:
        raise ValueError("forecast_accuracy needs at least one record")
    total_actual = sum(r.actual_units for r in records)
    total_forecast = sum(r.forecast_units for r in records)
    abs_error = sum(abs(r.actual_units - r.forecast_units) for r in records)
    if total_actual == 0:
        raise ValueError("forecast_accuracy needs non-zero actual units")
    wmape = abs_error / total_actual
    return {
        "wmape": round(wmape, 4),
        "accuracy": round(1 - wmape, 4),
        "bias": round((total_forecast - total_actual) / total_actual, 4),
        "weeks": len({r.week for r in records}),
        "records": len(records),
    }


def fill_rate(records: list[WeeklyRecord]) -> float:
    """Share of ordered units actually shipped."""
    ordered = sum(r.ordered_units for r in records)
    if ordered == 0:
        raise ValueError("fill_rate needs non-zero ordered units")
    return round(sum(r.shipped_units for r in records) / ordered, 4)


def otif(records: list[WeeklyRecord]) -> float:
    """On-time-in-full: on-time units over ordered units."""
    ordered = sum(r.ordered_units for r in records)
    if ordered == 0:
        raise ValueError("otif needs non-zero ordered units")
    return round(sum(r.on_time_units for r in records) / ordered, 4)


def inventory_turns(records: list[WeeklyRecord]) -> float:
    """Annualised inventory turns: shipped units * 52/weeks over on-hand."""
    weeks = len({r.week for r in records})
    if weeks == 0:
        raise ValueError("inventory_turns needs at least one week")
    shipped = sum(r.shipped_units for r in records)
    on_hand = sum(r.on_hand_units for r in records)
    if on_hand == 0:
        raise ValueError("inventory_turns needs non-zero on-hand units")
    return round(shipped * (52 / weeks) / on_hand, 2)


def compute_kpis(records: list[WeeklyRecord]) -> dict:
    """All four governed supply-chain KPIs in one call."""
    fa = forecast_accuracy(records)
    return {
        "forecast_accuracy": fa["accuracy"],
        "forecast_wmape": fa["wmape"],
        "forecast_bias": fa["bias"],
        "fill_rate": fill_rate(records),
        "otif": otif(records),
        "inventory_turns": inventory_turns(records),
        "records": len(records),
        "weeks": fa["weeks"],
    }


def exceptions(records: list[WeeklyRecord],
               wmape_threshold: float = 0.15) -> list[dict]:
    """Decision-support exceptions: SKU/weeks needing a planner's action.

    A record is an exception when its forecast error is above the
    threshold, its fill rate is below 90%, or its lead time is over
    10 days. Each exception carries a recommended action, so the table
    is a workflow queue, not just a report.
    """
    out: list[dict] = []
    for r in records:
        reasons: list[str] = []
        if r.actual_units and abs(r.actual_units - r.forecast_units) / r.actual_units > wmape_threshold:
            reasons.append("forecast error above 15%")
        if r.ordered_units and r.shipped_units / r.ordered_units < 0.90:
            reasons.append("fill rate below 90%")
        if r.lead_time_days > 10:
            reasons.append("lead time over 10 days")
        if reasons:
            action = ("Re-plan forecast and expedite shipment" if len(reasons) > 1
                      else "Review forecast inputs" if "forecast error" in reasons[0]
                      else "Expedite shipment" if "fill rate" in reasons[0]
                      else "Check supplier lead time")
            out.append({"sku": r.sku, "plant": r.plant, "domain": r.domain,
                        "week": r.week, "reasons": reasons, "action": action})
    return out


# --- Reusable application components -------------------------------------

def kpi_card(title: str, value, unit: str = "", trend: str = "") -> dict:
    """One reusable KPI card component, as a renderable spec."""
    if not title:
        raise ValueError("kpi_card needs a title")
    return {"component": "kpi_card", "title": title, "value": value,
            "unit": unit, "trend": trend}


def filter_bar(domains: list[str], plants: list[str],
               weeks: list[int]) -> dict:
    """Reusable filter-bar component spec for the dashboard."""
    return {"component": "filter_bar",
            "domains": sorted(set(domains)), "plants": sorted(set(plants)),
            "weeks": sorted(set(weeks))}


def chart_spec(kind: str, title: str, series: dict) -> dict:
    """Reusable chart component spec (line/bar), data included."""
    if kind not in ("line", "bar"):
        raise ValueError("chart_spec kind must be 'line' or 'bar'")
    return {"component": "chart", "kind": kind, "title": title,
            "series": series}


class EnterpriseDataClient:
    """Paginated client over an enterprise data source (in-memory stand-in).

    Mirrors the paginated API adapter in ``sources.py``: callers page
    through records instead of loading the whole feed at once, and a
    bad page size is rejected instead of silently returning everything.
    """

    def __init__(self, records: list[WeeklyRecord]):
        self._records = list(records)

    def fetch_page(self, page: int, page_size: int) -> dict:
        if page < 1:
            raise ValueError("page must be >= 1")
        if page_size < 1 or page_size > 100:
            raise ValueError("page_size must be between 1 and 100")
        start = (page - 1) * page_size
        page_rows = self._records[start:start + page_size]
        return {"page": page, "page_size": page_size,
                "total": len(self._records),
                "rows": [r.__dict__ for r in page_rows],
                "has_more": start + page_size < len(self._records)}

    def fetch_all(self, page_size: int = 25) -> list[dict]:
        rows: list[dict] = []
        page = 1
        while True:
            result = self.fetch_page(page, page_size)
            rows.extend(result["rows"])
            if not result["has_more"]:
                return rows
            page += 1


def build_dashboard(records: list[WeeklyRecord]) -> dict:
    """Assemble the full dashboard spec: KPIs, filters, charts, exceptions."""
    if not records:
        raise ValueError("build_dashboard needs at least one record")
    kpis = compute_kpis(records)
    weekly_actual = {}
    weekly_forecast = {}
    for r in records:
        weekly_actual[r.week] = weekly_actual.get(r.week, 0) + r.actual_units
        weekly_forecast[r.week] = weekly_forecast.get(r.week, 0) + r.forecast_units
    weeks = sorted(weekly_actual)
    return {
        "title": "Supply Chain Analytics",
        "kpis": [
            kpi_card("Forecast accuracy", kpis["forecast_accuracy"], "", "higher is better"),
            kpi_card("Fill rate", kpis["fill_rate"], "", "higher is better"),
            kpi_card("OTIF", kpis["otif"], "", "higher is better"),
            kpi_card("Inventory turns", kpis["inventory_turns"], "x / year", "higher is better"),
        ],
        "filters": filter_bar([r.domain for r in records],
                              [r.plant for r in records], weeks),
        "charts": [
            chart_spec("line", "Forecast vs actual by week",
                       {"forecast": [weekly_forecast[w] for w in weeks],
                        "actual": [weekly_actual[w] for w in weeks],
                        "weeks": weeks}),
        ],
        "exceptions": exceptions(records),
        "kpi_summary": kpis,
    }


def dashboard_json(records: list[WeeklyRecord]) -> str:
    """The dashboard spec as JSON — what the front end actually receives."""
    return json.dumps(build_dashboard(records), indent=2, sort_keys=True)
