"""Investment-oversight analytics for SMA portfolios.

Synthetic-data tools mirroring an oversight workflow: tracking error,
Brinson-style allocation/selection attribution, risk-exposure drift,
anomaly flags, and cross-account dispersion. Standard library only.
"""
import math
import statistics


def tracking_error(portfolio_returns, benchmark_returns, periods_per_year=252):
    """Annualised stdev of active returns."""
    if len(portfolio_returns) != len(benchmark_returns) or len(portfolio_returns) < 2:
        raise ValueError("return series must match and have >=2 points")
    active = [p - b for p, b in zip(portfolio_returns, benchmark_returns)]
    return statistics.stdev(active) * math.sqrt(periods_per_year)


def active_return(portfolio_returns, benchmark_returns):
    """Compounded portfolio return minus compounded benchmark return."""
    def compound(rs):
        v = 1.0
        for r in rs:
            v *= 1.0 + r
        return v - 1.0
    return compound(portfolio_returns) - compound(benchmark_returns)


def brinson_attribution(port_weights, bench_weights, port_returns, bench_returns):
    """Single-period Brinson-Fachler attribution by segment.

    Returns dict segment -> {allocation, selection, interaction, total}
    plus a 'total' key; segment totals sum to the active return.
    """
    segments = set(port_weights) | set(bench_weights)
    bench_total = sum(bench_weights.get(s, 0.0) * bench_returns.get(s, 0.0) for s in segments)
    out = {}
    for s in sorted(segments):
        wp, wb = port_weights.get(s, 0.0), bench_weights.get(s, 0.0)
        rp, rb = port_returns.get(s, 0.0), bench_returns.get(s, 0.0)
        alloc = (wp - wb) * (rb - bench_total)
        select = wb * (rp - rb)
        interact = (wp - wb) * (rp - rb)
        out[s] = {"allocation": alloc, "selection": select,
                  "interaction": interact, "total": alloc + select + interact}
    out["total"] = {k: sum(v[k] for v in out.values()) for k in
                    ("allocation", "selection", "interaction", "total")}
    return out


def exposure_drift(port_weights, bench_weights):
    """Active weight per segment, largest absolute drift first."""
    segments = set(port_weights) | set(bench_weights)
    drift = {s: port_weights.get(s, 0.0) - bench_weights.get(s, 0.0) for s in segments}
    return dict(sorted(drift.items(), key=lambda kv: -abs(kv[1])))


def flag_anomalies(active_returns, z_threshold=3.0):
    """Indices whose active return is a z-score outlier vs the series."""
    if len(active_returns) < 3:
        return []
    mu = statistics.mean(active_returns)
    sd = statistics.pstdev(active_returns)
    if sd == 0:
        return []
    return [i for i, r in enumerate(active_returns) if abs(r - mu) / sd >= z_threshold]


def cross_account_dispersion(account_active_returns):
    """Mean/stdev/min/max of active return across accounts."""
    vals = list(account_active_returns.values())
    if not vals:
        raise ValueError("no accounts")
    return {"accounts": len(vals), "mean": statistics.mean(vals),
            "stdev": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
            "min": min(vals), "max": max(vals)}


def oversight_report(portfolio_returns, benchmark_returns,
                     port_weights, bench_weights, port_seg_returns, bench_seg_returns):
    """Bundle the month-end oversight checks into one dict."""
    active = [p - b for p, b in zip(portfolio_returns, benchmark_returns)]
    return {
        "active_return": active_return(portfolio_returns, benchmark_returns),
        "tracking_error": tracking_error(portfolio_returns, benchmark_returns),
        "attribution": brinson_attribution(port_weights, bench_weights,
                                           port_seg_returns, bench_seg_returns),
        "exposure_drift": exposure_drift(port_weights, bench_weights),
        "anomaly_days": flag_anomalies(active),
    }
