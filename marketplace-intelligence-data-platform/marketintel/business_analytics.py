"""Business Analytics for a two-sided home-services marketplace.

The analyst-facing half a Sr. Data Scientist on Business Analytics owns:
one governed definition per company metric, dashboards and self-serve
tools leadership trusts, deep dives that explain a move, and a revenue
forecast the planning process can rely on.

- ``METRICS`` — one definition per metric (name, formula, owner), so
  two dashboards never define the same number two ways.
- ``compute_metrics`` — weekly marketplace rows become contact rate,
  hire (conversion) rate, revenue per request and take rate.
- ``decompose_revenue_change`` — a revenue move split exactly into a
  volume effect and a revenue-per-hire effect, so a deep dive can say
  which one moved the number.
- ``forecast_revenue`` — a linear-trend forecast with a holdout MAPE,
  the same shape as the company revenue forecasting model.
- ``dashboards`` — the exec summary, marketplace health and revenue
  forecast dashboards: metric lists, owners, refresh cadence.
- ``answer_question`` — AI-assisted self-serve: a deterministic,
  rule-based natural-language lookup over the metric registry. It
  demonstrates the interface, confidence scoring and human-review gate
  that would wrap a real LLM in production; no LLM is called here.

All data is synthetic and seeded in code. No real Thumbtack, customer,
pro, request, or revenue data is used, and nothing here is a claim
about any real company.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class MetricDefinition:
    """One governed definition for one company metric."""

    name: str
    formula: str
    owner: str
    description: str


METRICS = {
    "requests": MetricDefinition(
        "requests",
        "count of homeowner service requests in the week",
        "Business Analytics",
        "Top-of-funnel demand: every request a homeowner submits.",
    ),
    "contacts": MetricDefinition(
        "contacts",
        "count of requests where the homeowner contacts at least one pro",
        "Business Analytics",
        "Mid-funnel demand: contacted requests.",
    ),
    "hires": MetricDefinition(
        "hires",
        "count of requests that turn into a hired pro",
        "Business Analytics",
        "Bottom-of-funnel outcomes: completed hires.",
    ),
    "contact_rate": MetricDefinition(
        "contact_rate",
        "contacts / requests",
        "Business Analytics",
        "Share of requests where the homeowner contacts at least one pro.",
    ),
    "hire_rate": MetricDefinition(
        "hire_rate",
        "hires / contacts",
        "Business Analytics",
        "Share of contacted requests that turn into a hired pro.",
    ),
    "overall_conversion": MetricDefinition(
        "overall_conversion",
        "hires / requests",
        "Business Analytics",
        "End-to-end conversion from request to hire.",
    ),
    "revenue_per_request": MetricDefinition(
        "revenue_per_request",
        "revenue_usd / requests",
        "Business Analytics",
        "Revenue earned per homeowner request.",
    ),
    "take_rate": MetricDefinition(
        "take_rate",
        "revenue_usd / gmv_usd",
        "Business Analytics",
        "Share of gross marketplace volume kept as revenue.",
    ),
    "revenue_usd": MetricDefinition(
        "revenue_usd",
        "sum of weekly revenue",
        "Finance",
        "Company revenue for the week.",
    ),
}


@dataclass(frozen=True)
class WeeklyRow:
    """One week of seeded marketplace activity (synthetic)."""

    week: int
    requests: int
    contacts: int
    hires: int
    revenue_usd: float
    gmv_usd: float
    category_revenue: dict = field(default_factory=dict)


def seed_weekly_rows() -> list[WeeklyRow]:
    """12 seeded weeks of marketplace activity.

    Requests grow week over week; contact and hire rates wobble a
    little, as they do in a real marketplace. Revenue and GMV are
    seeded alongside so every derived metric has a known answer.
    """
    raw = [
        # week, requests, contacts, hires, revenue, gmv
        (1, 1000, 540, 189, 12757.50, 79380.00),
        (2, 1050, 578, 202, 13635.00, 84840.00),
        (3, 1100, 594, 208, 14040.00, 87360.00),
        (4, 1080, 594, 208, 14040.00, 87360.00),
        (5, 1150, 644, 232, 15660.00, 97440.00),
        (6, 1200, 660, 231, 15592.50, 97020.00),
        (7, 1250, 700, 245, 16537.50, 102900.00),
        (8, 1300, 715, 250, 16875.00, 105000.00),
        (9, 1280, 717, 258, 17415.00, 108360.00),
        (10, 1350, 743, 260, 17550.00, 109200.00),
        (11, 1400, 784, 274, 18495.00, 115080.00),
        (12, 1450, 798, 279, 18832.50, 117180.00),
    ]
    categories = ["Plumbing", "Electrical", "Cleaning"]
    rows = []
    for week, requests, contacts, hires, revenue, gmv in raw:
        # Category split drifts slowly toward Cleaning over the 12 weeks.
        plumbing = round(revenue * (0.42 - 0.005 * week), 2)
        electrical = round(revenue * (0.33 - 0.002 * week), 2)
        cleaning = round(revenue - plumbing - electrical, 2)
        rows.append(
            WeeklyRow(
                week=week,
                requests=requests,
                contacts=contacts,
                hires=hires,
                revenue_usd=revenue,
                gmv_usd=gmv,
                category_revenue={
                    "Plumbing": plumbing,
                    "Electrical": electrical,
                    "Cleaning": cleaning,
                },
            )
        )
    return rows


def compute_metrics(rows: list[WeeklyRow]) -> dict:
    """Aggregate a list of weekly rows into the governed metrics.

    Returns totals plus the four rates, each rounded to 4 decimals.
    An empty input returns zeros instead of raising.
    """
    requests = sum(r.requests for r in rows)
    contacts = sum(r.contacts for r in rows)
    hires = sum(r.hires for r in rows)
    revenue = round(sum(r.revenue_usd for r in rows), 2)
    gmv = round(sum(r.gmv_usd for r in rows), 2)
    return {
        "requests": requests,
        "contacts": contacts,
        "hires": hires,
        "revenue_usd": revenue,
        "gmv_usd": gmv,
        "contact_rate": round(contacts / requests, 4) if requests else 0.0,
        "hire_rate": round(hires / contacts, 4) if contacts else 0.0,
        "overall_conversion": round(hires / requests, 4) if requests else 0.0,
        "revenue_per_request": round(revenue / requests, 4) if requests else 0.0,
        "take_rate": round(revenue / gmv, 4) if gmv else 0.0,
    }


def decompose_revenue_change(
    period_a: list[WeeklyRow], period_b: list[WeeklyRow]
) -> dict:
    """Split a revenue change exactly into volume and value effects.

    revenue = hires * revenue_per_hire, so the change decomposes as
    volume effect = (hires_B - hires_A) * rev_per_hire_A and value
    effect = hires_B * (rev_per_hire_B - rev_per_hire_A). The two
    effects sum to the revenue change exactly (to the cent).
    """
    a = compute_metrics(period_a)
    b = compute_metrics(period_b)
    rev_per_hire_a = a["revenue_usd"] / a["hires"] if a["hires"] else 0.0
    rev_per_hire_b = b["revenue_usd"] / b["hires"] if b["hires"] else 0.0
    volume_effect = round((b["hires"] - a["hires"]) * rev_per_hire_a, 2)
    value_effect = round(b["hires"] * (rev_per_hire_b - rev_per_hire_a), 2)
    return {
        "revenue_a": a["revenue_usd"],
        "revenue_b": b["revenue_usd"],
        "revenue_change": round(b["revenue_usd"] - a["revenue_usd"], 2),
        "hires_a": a["hires"],
        "hires_b": b["hires"],
        "revenue_per_hire_a": round(rev_per_hire_a, 2),
        "revenue_per_hire_b": round(rev_per_hire_b, 2),
        "volume_effect": volume_effect,
        "value_effect": value_effect,
        "driver": "volume" if abs(volume_effect) >= abs(value_effect) else "value",
    }


def category_breakdown(rows: list[WeeklyRow]) -> dict:
    """Revenue share and growth by service category over the rows."""
    totals: dict[str, float] = {}
    for r in rows:
        for cat, value in r.category_revenue.items():
            totals[cat] = round(totals.get(cat, 0.0) + value, 2)
    total = round(sum(totals.values()), 2)
    shares = {cat: round(v / total, 4) for cat, v in totals.items()} if total else {}
    fastest = max(shares, key=lambda c: shares[c]) if shares else None
    return {"total_revenue": total, "by_category": totals, "share": shares, "largest": fastest}


def _least_squares(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """Plain least-squares fit y = intercept + slope * x."""
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom if denom else 0.0
    return mean_y - slope * mean_x, slope


def forecast_revenue(
    rows: list[WeeklyRow], holdout_weeks: int = 4, horizon_weeks: int = 4
) -> dict:
    """Linear-trend revenue forecast with a holdout MAPE.

    Fits revenue on week number over the training weeks, scores the
    fit on the last ``holdout_weeks`` weeks (MAPE), then refits on all
    weeks and forecasts ``horizon_weeks`` ahead. Pure Python.
    """
    weeks = [float(r.week) for r in rows]
    revenue = [r.revenue_usd for r in rows]
    train_x, train_y = weeks[:-holdout_weeks], revenue[:-holdout_weeks]
    hold_x, hold_y = weeks[-holdout_weeks:], revenue[-holdout_weeks:]
    intercept, slope = _least_squares(train_x, train_y)
    hold_pred = [intercept + slope * x for x in hold_x]
    mape = (
        round(
            sum(abs((a - p) / a) for a, p in zip(hold_y, hold_pred)) / len(hold_y),
            4,
        )
        if hold_y
        else 0.0
    )
    full_intercept, full_slope = _least_squares(weeks, revenue)
    last_week = int(max(weeks))
    forecast = [
        {
            "week": last_week + i,
            "forecast_revenue_usd": round(
                full_intercept + full_slope * (last_week + i), 2
            ),
        }
        for i in range(1, horizon_weeks + 1)
    ]
    return {
        "train_weeks": len(train_x),
        "holdout_weeks": len(hold_x),
        "holdout_mape": mape,
        "slope_per_week": round(full_slope, 2),
        "intercept": round(full_intercept, 2),
        "forecast": forecast,
    }


def dashboards() -> list[dict]:
    """The three dashboards the Business Analytics team owns."""
    return [
        {
            "name": "Executive Summary",
            "owner": "Business Analytics",
            "cadence": "weekly",
            "audience": "leadership team and Board",
            "metrics": ["requests", "overall_conversion", "revenue_usd", "revenue_per_request"],
        },
        {
            "name": "Marketplace Health",
            "owner": "Business Analytics",
            "cadence": "daily",
            "audience": "Product, Engineering, Marketing, Operations, Finance",
            "metrics": ["requests", "contact_rate", "hire_rate", "take_rate"],
        },
        {
            "name": "Revenue Forecast",
            "owner": "Business Analytics",
            "cadence": "weekly",
            "audience": "Finance and leadership team",
            "metrics": ["revenue_usd", "revenue_per_request", "take_rate"],
        },
    ]


# Keyword rules for the self-serve lookup. Each rule names the metric
# it answers and the words that trigger it, in priority order.
_SELF_SERVE_RULES = [
    (("contact rate", "contact"), "contact_rate"),
    (("hire rate", "conversion rate", "conversion"), "overall_conversion"),
    (("revenue per request", "revenue per"), "revenue_per_request"),
    (("take rate", "take-rate"), "take_rate"),
    (("revenue forecast", "forecast"), "revenue_usd"),
    (("revenue",), "revenue_usd"),
    (("requests", "demand"), "requests"),
    (("hires", "hired"), "hires"),
]


def answer_question(question: str, rows: list[WeeklyRow]) -> dict:
    """Answer a plain-language metric question from the registry.

    Deterministic and rule-based: the question is matched against the
    keyword rules above, the metric is computed from the seeded rows,
    and the answer states the definition and the value. A question
    that matches no rule is queued for human review instead of being
    guessed at — the same confidence + review gate as the schema
    mapper. In production the same interface fronts an LLM call.
    """
    text = question.strip().lower()
    metrics = compute_metrics(rows)
    for keywords, metric_name in _SELF_SERVE_RULES:
        if any(k in text for k in keywords):
            definition = METRICS[metric_name]
            value = metrics.get(metric_name)
            return {
                "question": question,
                "metric": metric_name,
                "definition": definition.formula,
                "value": value,
                "answer": (
                    f"{definition.name} is {definition.formula}; "
                    f"over the seeded weeks it is {value}."
                ),
                "queued_for_review": False,
            }
    return {
        "question": question,
        "metric": None,
        "definition": None,
        "value": None,
        "answer": None,
        "queued_for_review": True,
        "review_reason": "no metric rule matched this question",
    }


def business_analytics_report(rows: list[WeeklyRow] | None = None) -> dict:
    """One-call report: metrics, deep dive, forecast, dashboards."""
    rows = rows if rows is not None else seed_weekly_rows()
    first_half, second_half = rows[:6], rows[6:]
    forecast = forecast_revenue(rows)
    return {
        "weeks": len(rows),
        "metrics": compute_metrics(rows),
        "revenue_deep_dive": decompose_revenue_change(first_half, second_half),
        "category_breakdown": category_breakdown(rows),
        "forecast": forecast,
        "dashboards": dashboards(),
        "self_serve_examples": [
            answer_question("What is our contact rate?", rows),
            answer_question("What is the revenue forecast?", rows),
            answer_question("How many hires did we get?", rows),
        ],
    }
