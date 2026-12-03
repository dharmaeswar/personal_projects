"""Macro-strategy attribution for a product-specialist / client-reporting workflow.

A Macro Strategies product specialist answers the same question for every
client, RFP and pitch book: where did this portfolio's return come from?
This module decomposes a portfolio return along the three cuts the desk
actually talks about — market, signal and theme — so each cut reconciles
exactly to the portfolio return and can be quoted in a client-ready
response without re-deriving numbers by hand.

- :func:`macro_attribution` — per-component contributions plus a group
  table for each of the market / signal / theme dimensions. Every
  dimension's groups sum exactly to the portfolio return.
- :func:`top_drivers` — the largest positive contributors and the
  largest detractors, for the "what drove performance" paragraph.
- :func:`rfp_summary_text` — a short plain-language summary in the shape
  of a written answer to an investment question (philosophy, process,
  performance, drivers), ready to paste into an RFP response or pitch
  collateral and check against the numbers.
- :func:`attribution_csv_rows` — the same tables as CSV rows, so the
  numbers open directly in Excel for a client or consultant to verify.

All inputs are plain numbers supplied by the caller. The demo and tests
use a small synthetic, hand-computed book so every golden value can be
checked by hand; nothing here describes a real fund, real positions or
real returns.
"""

import csv


DIMENSIONS = ("market", "signal", "theme")


def _check_weights(components, tol=1e-9):
    total = sum(c["weight"] for c in components)
    if abs(total - 1.0) > tol:
        raise ValueError("component weights must sum to 1, got %r" % (total,))


def macro_attribution(components):
    """Decompose a portfolio return by market, signal and theme.

    Each component is a dict with ``name``, ``market``, ``signal``,
    ``theme``, ``weight`` and ``return``. Weights must sum to 1.
    Returns a dict with the portfolio return, each component's
    contribution (weight times return), and one group table per
    dimension — each table's contributions sum exactly to the
    portfolio return, so any dimension can be quoted on its own.
    """
    components = list(components)
    if not components:
        raise ValueError("at least one component is required")
    for key in ("name", "market", "signal", "theme", "weight", "return"):
        for c in components:
            if key not in c:
                raise ValueError("component %r is missing %r" % (c, key))
    _check_weights(components)
    rows = []
    for c in components:
        rows.append({
            "name": c["name"],
            "market": c["market"],
            "signal": c["signal"],
            "theme": c["theme"],
            "weight": c["weight"],
            "return": c["return"],
            "contribution": c["weight"] * c["return"],
        })
    portfolio_return = sum(r["contribution"] for r in rows)
    groups = {}
    for dim in DIMENSIONS:
        table = {}
        for r in rows:
            key = r[dim]
            table.setdefault(key, {"group": key, "contribution": 0.0,
                                   "components": []})
            table[key]["contribution"] += r["contribution"]
            table[key]["components"].append(r["name"])
        ordered = sorted(table.values(),
                         key=lambda g: g["contribution"], reverse=True)
        for g in ordered:
            g["share"] = (g["contribution"] / portfolio_return
                          if portfolio_return != 0 else 0.0)
        groups[dim] = ordered
    return {
        "components": rows,
        "portfolio_return": portfolio_return,
        "groups": groups,
    }


def top_drivers(result, n=3):
    """Largest contributors and largest detractors in a result.

    Returns ``{"top_contributors": [...], "top_detractors": [...]}``,
    each a list of (name, contribution) pairs sorted by size, at most
    ``n`` entries each. A component that detracts is never listed as a
    contributor, and vice versa.
    """
    rows = sorted(result["components"],
                  key=lambda r: r["contribution"], reverse=True)
    contributors = [(r["name"], r["contribution"]) for r in rows
                    if r["contribution"] > 0][:n]
    detractors = [(r["name"], r["contribution"]) for r in reversed(rows)
                  if r["contribution"] < 0][:n]
    return {"top_contributors": contributors, "top_detractors": detractors}


def rfp_summary_text(result, strategy_name, period):
    """Plain-language client-ready summary of an attribution result.

    Written as the answer to "what drove performance this period":
    the portfolio return, the biggest driver in each dimension, and
    the largest detractor, each with its contribution in percentage
    points. Every number in the text comes from the computed result,
    so the text and the CSV tables always agree.
    """
    drivers = top_drivers(result)
    lines = [
        "%s returned %.2f%% in %s." % (
            strategy_name, result["portfolio_return"] * 100, period),
    ]
    for dim in DIMENSIONS:
        top = result["groups"][dim][0]
        lines.append(
            "By %s, the largest driver was %s at %+.2f percentage points "
            "(%.1f%% of the return)." % (
                dim, top["group"], top["contribution"] * 100,
                top["share"] * 100))
    if drivers["top_contributors"]:
        name, contrib = drivers["top_contributors"][0]
        lines.append(
            "The largest single contributor was %s at %+.2f percentage "
            "points." % (name, contrib * 100))
    if drivers["top_detractors"]:
        name, contrib = drivers["top_detractors"][0]
        lines.append(
            "The largest detractor was %s at %+.2f percentage points." % (
                name, contrib * 100))
    return "\n".join(lines)


def attribution_csv_rows(result):
    """Attribution tables as CSV rows (header + one row per group).

    Columns: dimension, group, contribution, share_of_return,
    components. The rows for any one dimension sum to the portfolio
    return, so a reader can reconcile the table in Excel.
    """
    rows = [["dimension", "group", "contribution", "share_of_return",
             "components"]]
    for dim in DIMENSIONS:
        for g in result["groups"][dim]:
            rows.append([dim, g["group"], "%.6f" % g["contribution"],
                         "%.4f" % g["share"],
                         "; ".join(g["components"])])
    return rows


def write_rfp_csv(result, path):
    """Write :func:`attribution_csv_rows` to ``path`` (opens in Excel)."""
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(attribution_csv_rows(result))
    return path


def demo_book():
    """Seeded synthetic macro book used by the demo and the tests.

    Four components across three markets, three signals and three
    themes. Hand-computed portfolio return: 0.40*0.05 + 0.20*0.02 +
    0.25*(-0.04) + 0.15*0.08 = 0.026, i.e. +2.60%.
    """
    return [
        {"name": "US Rates Trend", "market": "Rates", "signal": "Trend",
         "theme": "Monetary policy", "weight": 0.40, "return": 0.05},
        {"name": "EU Rates Carry", "market": "Rates", "signal": "Carry",
         "theme": "Monetary policy", "weight": 0.20, "return": 0.02},
        {"name": "USD/JPY Momentum", "market": "FX", "signal": "Trend",
         "theme": "Dollar strength", "weight": 0.25, "return": -0.04},
        {"name": "Equity Index Mean Reversion", "market": "Equities",
         "signal": "Mean reversion", "theme": "Risk appetite",
         "weight": 0.15, "return": 0.08},
    ]
