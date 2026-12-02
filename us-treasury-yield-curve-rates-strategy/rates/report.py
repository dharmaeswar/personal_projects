"""Strategy-note generator: turns the analytics into a research note."""

from .curve import BENCHMARK_TENORS, curve_shape, fit_nelson_siegel
from .positioning import technicals
from .supply import (
    SEEDED_AUCTIONS,
    auction_stats,
    supply_pressure_score,
    supply_verdict,
    tenor_supply,
)
from .trades import build_trade_list, relative_value_screen

# Seeded synthetic benchmark par yields (percent) and a 60-day 10y history.
SEEDED_PAR_YIELDS_PCT = (4.35, 4.28, 4.12, 3.98, 3.85, 3.92, 4.05, 4.18, 4.42, 4.55)
SEEDED_10Y_HISTORY_PCT = [
    5.02, 5.00, 4.98, 5.01, 4.96, 4.93, 4.95, 4.90, 4.88, 4.91,
    4.86, 4.84, 4.87, 4.82, 4.80, 4.83, 4.78, 4.75, 4.77, 4.72,
    4.70, 4.73, 4.68, 4.66, 4.69, 4.64, 4.62, 4.65, 4.60, 4.58,
    4.61, 4.56, 4.54, 4.57, 4.52, 4.50, 4.53, 4.48, 4.46, 4.49,
    4.44, 4.42, 4.45, 4.40, 4.38, 4.41, 4.36, 4.34, 4.37, 4.32,
    4.30, 4.33, 4.28, 4.26, 4.29, 4.24, 4.22, 4.25, 4.20, 4.18,
]


def analyse():
    """Run the full pipeline on the seeded data; returns a result dict."""
    yields = [y / 100.0 for y in SEEDED_PAR_YIELDS_PCT]
    fit = fit_nelson_siegel(BENCHMARK_TENORS, yields)
    shape = curve_shape(fit)
    stats = auction_stats(SEEDED_AUCTIONS)
    score = supply_pressure_score(stats)
    tech = technicals(SEEDED_10Y_HISTORY_PCT[-1], SEEDED_10Y_HISTORY_PCT)
    z_2s10s = -0.4  # seeded slope z-score for the demo curve
    rv = relative_value_screen(BENCHMARK_TENORS, yields, fit)
    trades = build_trade_list(
        BENCHMARK_TENORS, yields, fit, shape, z_2s10s, score)
    return {
        "fit": fit,
        "shape": shape,
        "supply_stats": stats,
        "supply_score": score,
        "supply_verdict": supply_verdict(stats, score),
        "technicals": tech,
        "relative_value": rv,
        "trades": trades,
        "tenor_supply": tenor_supply(SEEDED_AUCTIONS),
    }


def strategy_note(result):
    """Render the analysis as a plain-text US rates strategy note."""
    f = result["fit"]
    s = result["shape"]
    st = result["supply_stats"]
    t = result["technicals"]
    lines = []
    lines.append("US RATES STRATEGY NOTE — TREASURY YIELD CURVE")
    lines.append("=" * 55)
    lines.append("")
    lines.append("SUMMARY")
    lines.append("  10y yield %.2f%%; 2s10s %.0f bp; 5s30s %.0f bp; "
                 "2s5s10s fly %.1f bp." % (
                     s["10y_yield_pct"], s["2s10s_bp"],
                     s["5s30s_bp"], s["2s5s10s_fly_bp"]))
    lines.append("  Curve fit RMSE %.1f bp. Supply pressure %.1f/100: %s"
                 % (f["rmse_bp"], result["supply_score"],
                    result["supply_verdict"]))
    lines.append("  10y technicals: z %.2f, 5d momentum %+.2f pp, RSI %.1f — %s; %s."
                 % (t["zscore"], t["momentum_5d_pp"], t["rsi_14d"],
                    t["level_read"], t["momentum_read"]))
    lines.append("")
    lines.append("YIELD CURVE (Nelson-Siegel fit, tau %.2f, beta0 %.4f)"
                 % (f["tau"], f["beta0"]))
    for tenor, yld, resid in zip(BENCHMARK_TENORS,
                                  SEEDED_PAR_YIELDS_PCT, f["residuals_bp"]):
        lines.append("  %5.2fy  %6.3f%%  residual %+6.1f bp"
                     % (tenor, yld, resid))
    lines.append("")
    lines.append("SUPPLY AND DEMAND")
    lines.append("  Gross $%.0f bn, maturing $%.0f bn, net $%.0f bn; "
                 "weighted bid-to-cover %.2f; worst tail %.1f bp."
                 % (st["gross_issuance_bn"], st["maturing_bn"],
                    st["net_issuance_bn"], st["weighted_bid_to_cover"],
                    st["worst_tail_bp"]))
    for row in result["tenor_supply"]:
        lines.append("  %5.2fy  net $%5.1f bn  cover %.2f  tail %.1f bp  %s"
                     % (row["tenor_years"], row["net_bn"],
                        row["bid_to_cover"], row["tail_bp"], row["demand"]))
    lines.append("")
    lines.append("RELATIVE VALUE (observed vs fitted curve)")
    for row in result["relative_value"]:
        lines.append("  %5.2fy  %6.3f%%  %+6.1f bp  %s"
                     % (row["tenor_years"], row["yield_pct"],
                        row["residual_bp"], row["flag"]))
    lines.append("")
    lines.append("TRADE IDEAS")
    for i, trade in enumerate(result["trades"], 1):
        lines.append("  %d. %s (%s)" % (i, trade["trade"], trade["direction"]))
        lines.append("     %s" % trade["rationale"])
        lines.append("     Risk: %s" % trade["risk"])
    lines.append("")
    lines.append("RISKS")
    lines.append("  Model risk: Nelson-Siegel smooths the curve and can miss "
                 "kinks at auction tenors.")
    lines.append("  Data risk: all inputs here are synthetic and seeded; "
                 "live work must re-fit on real market data.")
    lines.append("  Macro risk: a hawkish repricing or a demand shock moves "
                 "the whole curve at once.")
    return "\n".join(lines) + "\n"
