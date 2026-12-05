"""Plain-text and JSON desk report for the ETF analytics run."""

import json


def text_report(premium, signal, edge_bps, hedge, execution):
    lines = [
        "ETF PREMIUM & HEDGE ANALYTICS — DESK REPORT",
        f"iNAV per share: ${premium['inav_per_share']:.4f}  "
        f"market: ${premium['market_price']:.2f}  "
        f"premium: {premium['premium_bps']:.2f} bps",
        f"Stale-mark share of basket: {premium['stale_share_pct']:.2f}%",
        f"Arbitrage signal: {signal} (edge {edge_bps:.2f} bps after costs)",
        "Hedge ratios (per $1 of ETF notional): "
        + ", ".join(f"{k}={v}" for k, v in hedge.items()
                    if k not in ("intercept", "r_squared", "residual_sd")),
        f"Hedge effectiveness R-squared: {hedge['r_squared']:.4f}  "
        f"residual sd: {hedge['residual_sd']:.6f}",
        f"Execution: effective spread {execution['effective_spread_bps']:.2f} bps, "
        f"VWAP slippage {execution['vwap_slippage_bps']:.2f} bps, "
        f"impact {execution['impact_bps']:.2f} bps",
        f"Cheapest venue: {execution['cheapest_venue']} "
        f"({execution['cheapest_total_bps']:.2f} bps all-in)",
    ]
    return "\n".join(lines)


def json_report(premium, signal, edge_bps, hedge, execution):
    return json.dumps(
        {
            "premium": premium,
            "arbitrage": {"signal": signal, "edge_bps": edge_bps},
            "hedge": hedge,
            "execution": execution,
        },
        indent=2,
    )
