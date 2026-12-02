"""Trade recommendations: relative-value screen and curve-trade signals.

Ideas are generated from the fitted Nelson-Siegel curve, the supply
backdrop and the technical snapshot. They are illustrative strategy
research on synthetic data — not investment advice and not real trades.
"""


def relative_value_screen(tenors, yields, fit, threshold_bp=3.0):
    """Flag tenors trading cheap/rich versus the fitted smooth curve.

    Residual = observed minus fitted (bp). Positive residual = yield
    above the smooth curve = cheap in price terms.
    """
    rows = []
    for t, y, resid in zip(tenors, yields, fit["residuals_bp"]):
        if resid >= threshold_bp:
            flag = "CHEAP"
        elif resid <= -threshold_bp:
            flag = "RICH"
        else:
            flag = "FAIR"
        rows.append({
            "tenor_years": t,
            "yield_pct": round(y * 100.0, 3),
            "residual_bp": round(resid, 1),
            "flag": flag,
        })
    return rows


def curve_trade_signal(shape, z_2s10s):
    """Steepener / flattener signal from the 2s10s slope and its z-score."""
    slope = shape["2s10s_bp"]
    if z_2s10s <= -1.0 and slope < 100:
        return {
            "trade": "2s10s steepener",
            "direction": "long 2y / short 10y",
            "rationale": ("2s10s is flat vs history (z %.2f) at %.0f bp; "
                          "a steeper curve is the base case as front-end "
                          "cuts are priced in." % (z_2s10s, slope)),
            "risk": "A hawkish repricing flattens the curve further.",
        }
    if z_2s10s >= 1.0:
        return {
            "trade": "2s10s flattener",
            "direction": "short 2y / long 10y",
            "rationale": ("2s10s is steep vs history (z %.2f) at %.0f bp; "
                          "mean reversion favours flattening." % (z_2s10s, slope)),
            "risk": "Further steepening on supply or term-premium repricing.",
        }
    return {
        "trade": "no curve trade",
        "direction": "flat",
        "rationale": ("2s10s at %.0f bp sits within its recent range "
                      "(z %.2f); no mean-reversion edge." % (slope, z_2s10s)),
        "risk": "Range-bound curve; carry dominates.",
    }


def butterfly_signal(shape):
    """2s5s10s butterfly signal from the fitted fly level."""
    fly = shape["2s5s10s_fly_bp"]
    if fly >= 8.0:
        return {
            "trade": "2s5s10s butterfly — sell the belly",
            "direction": "long wings / short 5y",
            "rationale": "Belly is %.1f bp rich to the wings; the fly looks stretched." % fly,
            "risk": "Belly can stay rich if supply concentrates in the wings.",
        }
    if fly <= -8.0:
        return {
            "trade": "2s5s10s butterfly — buy the belly",
            "direction": "short wings / long 5y",
            "rationale": "Belly is %.1f bp cheap to the wings; the fly looks stretched." % fly,
            "risk": "Belly can stay cheap if 5y supply stays heavy.",
        }
    return {
        "trade": "no butterfly trade",
        "direction": "flat",
        "rationale": "2s5s10s fly at %.1f bp is inside its normal band." % fly,
        "risk": "No edge; fly carry is small.",
    }


def build_trade_list(tenors, yields, fit, shape, z_2s10s, supply_score):
    """Assemble the strategy note's trade list, ranked by conviction."""
    ideas = []
    rv = relative_value_screen(tenors, yields, fit)
    cheap = [r for r in rv if r["flag"] == "CHEAP"]
    rich = [r for r in rv if r["flag"] == "RICH"]
    if cheap:
        t = cheap[0]
        ideas.append({
            "trade": "Relative value — buy %gy (cheap %.1f bp to curve)" % (t["tenor_years"], t["residual_bp"]),
            "direction": "long",
            "rationale": "Largest positive residual on the fitted curve; yield compensates vs neighbours.",
            "risk": "Residual can widen if the tenor cheapens further on supply.",
        })
    if rich:
        t = rich[0]
        ideas.append({
            "trade": "Relative value — sell %gy (rich %.1f bp to curve)" % (t["tenor_years"], abs(t["residual_bp"])),
            "direction": "short",
            "rationale": "Largest negative residual on the fitted curve; yield gives up value vs neighbours.",
            "risk": "Residual can compress further if demand concentrates here.",
        })
    ideas.append(curve_trade_signal(shape, z_2s10s))
    ideas.append(butterfly_signal(shape))
    if supply_score >= 60:
        ideas.append({
            "trade": "Duration underweight into heavy supply",
            "direction": "short duration",
            "rationale": "Supply pressure score %.1f/100: net issuance plus soft auctions argue for caution." % supply_score,
            "risk": "A demand surprise (strong auction, flight to quality) rallies duration.",
        })
    return [i for i in ideas if i["trade"] != "no curve trade"
            and i["trade"] != "no butterfly trade"] or ideas
