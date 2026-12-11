"""Daily PnL explain and market-data timeseries QC for a commodity book.

This is the production-support side of risk & PnL: before anyone trusts
a PnL number, the input timeseries is checked (duplicates, missing or
non-positive marks, out-of-order dates, stale repeats), and the day's
PnL is explained by risk factor -- delta, gamma, vega and theta from
the prior day's Greeks -- against the full-reprice actual. Whatever the
Taylor approximation cannot explain lands in ``residual``; a large
residual is a break to investigate, not a number to publish silently.

Positions use the same dict shape as ``commodities.risk``:
{"type": "future"/"call"/"put", "commodity": str, "qty": float,
 "strike": float (options), "T": float (options), "sigma": float}.
All data handled here in tests/demos is synthetic and seeded.
"""

from __future__ import annotations

from .pricing import black76_greeks
from .risk import book_value


def validate_timeseries(rows: list[dict]) -> list[str]:
    """QC a list of {"date", "commodity", "futures", "vol"} marks.

    Returns a list of human-readable issues (empty = clean). Checks:
    duplicate (date, commodity) keys, non-positive futures/vol marks,
    dates out of order within a commodity, and stale repeats (same
    futures price three marks running, which usually means a feed
    stopped updating rather than a market that stopped moving).
    """
    issues: list[str] = []
    seen: set[tuple[str, str]] = set()
    last_date: dict[str, str] = {}
    run: dict[str, tuple[float, int]] = {}
    for row in rows:
        key = (row["date"], row["commodity"])
        if key in seen:
            issues.append(f"duplicate mark {key[1]} {key[0]}")
        seen.add(key)
        if row["futures"] <= 0:
            issues.append(f"non-positive futures {key[1]} {key[0]}: {row['futures']}")
        if row.get("vol") is not None and row["vol"] <= 0:
            issues.append(f"non-positive vol {key[1]} {key[0]}: {row['vol']}")
        prev = last_date.get(row["commodity"])
        if prev is not None and row["date"] < prev:
            issues.append(f"out-of-order date {key[1]} {key[0]} after {prev}")
        last_date[row["commodity"]] = max(prev or row["date"], row["date"])
        price, count = run.get(row["commodity"], (None, 0))
        count = count + 1 if price == row["futures"] else 1
        run[row["commodity"]] = (row["futures"], count)
        if count == 3:
            issues.append(f"stale mark {key[1]}: {row['futures']} repeated 3x to {key[0]}")
    return issues


def pnl_explain(
    positions: list[dict],
    prev_futures: dict[str, float],
    curr_futures: dict[str, float],
    r: float,
    vol_shifts: dict[str, float] | None = None,
    days: float = 1.0,
) -> dict:
    """Explain one day's PnL by risk factor vs the full-reprice actual.

    Delta/gamma use the futures move, vega the per-commodity vol shift
    (absolute, e.g. 0.01 = 1 vol point), theta the elapsed days. Option
    positions are repriced for the actual with T aged by ``days`` and
    sigma shifted, so the residual isolates Taylor-approximation error
    plus any unexplained move -- exactly the break a PnL desk chases.
    """
    vol_shifts = vol_shifts or {}
    aged = []
    for p in positions:
        q = dict(p)
        if q["type"] in ("call", "put"):
            q["T"] = max(q["T"] - days / 365.0, 1e-6)
            q["sigma"] = max(q["sigma"] + vol_shifts.get(q["commodity"], 0.0), 1e-6)
        aged.append(q)
    actual = book_value(aged, curr_futures, r) - book_value(positions, prev_futures, r)

    delta_pnl = gamma_pnl = vega_pnl = theta_pnl = 0.0
    for p in positions:
        c = p["commodity"]
        move = curr_futures[c] - prev_futures[c]
        if p["type"] == "future":
            delta_pnl += p["qty"] * move
            continue
        g = black76_greeks(prev_futures[c], p["strike"], p["T"], r, p["sigma"], p["type"])
        delta_pnl += p["qty"] * g["delta"] * move
        gamma_pnl += p["qty"] * 0.5 * g["gamma"] * move * move
        vega_pnl += p["qty"] * g["vega"] * vol_shifts.get(c, 0.0)
        theta_pnl += p["qty"] * g["theta"] * days / 365.0
    explained = delta_pnl + gamma_pnl + vega_pnl + theta_pnl
    return {
        "actual_pnl": round(actual, 2),
        "delta": round(delta_pnl, 2),
        "gamma": round(gamma_pnl, 2),
        "vega": round(vega_pnl, 2),
        "theta": round(theta_pnl, 2),
        "explained": round(explained, 2),
        "residual": round(actual - explained, 2),
    }


def daily_pnl_series(
    positions: list[dict],
    history: list[dict[str, float]],
    r: float,
    break_threshold: float = 500.0,
) -> list[dict]:
    """Run pnl_explain over consecutive daily futures marks.

    ``history`` is a list of {commodity: futures} snapshots, oldest
    first. Each output row carries the day index, actual PnL,
    cumulative PnL, residual, and ``is_break`` when |residual| exceeds
    ``break_threshold`` -- the support-rotation triage list.
    """
    rows = []
    cumulative = 0.0
    for i in range(1, len(history)):
        ex = pnl_explain(positions, history[i - 1], history[i], r)
        cumulative += ex["actual_pnl"]
        rows.append({
            "day": i,
            "actual_pnl": ex["actual_pnl"],
            "cumulative_pnl": round(cumulative, 2),
            "residual": ex["residual"],
            "is_break": abs(ex["residual"]) > break_threshold,
        })
    return rows
