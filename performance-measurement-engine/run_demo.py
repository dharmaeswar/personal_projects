"""Demo: a synthetic private-markets fund quarter, end to end."""

from perf import (
    Flow, Valuation, time_weighted_return, modified_dietz, irr,
    NavPeriod, roll_forward, reconcile, chain_roll_forward,
    excess_series, FeeTerms, gross_to_net, check_value_neutrality,
    blend_return, drift_report, reconcile_values, diagnose_deviation,
    brinson_attribution, risk_decomposition, stock_selection_scores,
    information_coefficient, tracking_error,
)

# A synthetic fund quarter: NAV 1,000,000, a 200,000 call mid-quarter,
# a 50,000 distribution late in the quarter.
START, MID, LATE, END = 0.0, 45.0, 80.0, 90.0
START_NAV, MID_MARK, LATE_MARK, END_NAV = 1_000_000.0, 1_050_000.0, 1_280_000.0, 1_300_000.0


def main():
    flows = [Flow(MID, 200_000.0), Flow(LATE, -50_000.0)]
    marks = [Valuation(START, START_NAV), Valuation(MID, MID_MARK),
             Valuation(LATE, LATE_MARK), Valuation(END, END_NAV)]
    twr = time_weighted_return(START_NAV, END_NAV, flows, marks,
                               start_day=START, end_day=END)
    dietz = modified_dietz(START_NAV, END_NAV, flows, start_day=START, end_day=END)
    money_weighted = irr([(0.0, -1_000_000.0), (45 / 365, -200_000.0),
                          (80 / 365, 50_000.0), (90 / 365, 1_300_000.0)])
    print("TWR:             %.4f%%" % (twr * 100))
    print("Modified Dietz:  %.4f%%" % (dietz * 100))
    print("IRR (annualised): %.4f%%" % (money_weighted * 100))

    period = NavPeriod(beginning_nav=START_NAV, contributions=200_000.0,
                       distributions=50_000.0, income=30_000.0,
                       gains=120_000.0, ending_nav=END_NAV)
    residual, ok = reconcile(period)
    print("NAV roll-forward: computed %.2f, residual %.2f, reconciles: %s"
          % (roll_forward(period), residual, ok))
    chained = chain_roll_forward([period])
    print("Chained NAV:      %.2f" % chained)

    series = excess_series([0.12, 0.08, 0.10], [0.10, None, 0.08],
                           proxy_returns=[0.09, 0.07, 0.06])
    for row in series:
        print("Benchmark-relative: portfolio %.2f%% vs benchmark %.2f%% "
              "(filled: %s) -> excess %.4f%%"
              % (row["portfolio"] * 100, row["benchmark"] * 100,
                 row["filled"], row["excess"] * 100))

    bridge = gross_to_net(1_000_000.0, 100_000.0,
                          FeeTerms(management_fee_rate=0.01, carry_rate=0.20,
                                   hurdle_rate=0.08))
    print("Gross-to-net: gross %.2f%%, fee %.2f, carry %.2f, net %.2f%%"
          % (bridge["gross_return"] * 100, bridge["management_fee"],
             bridge["carry"], bridge["net_return"] * 100))

    neutral, details = check_value_neutrality(100.0, 110.0, 50.0, 0.0)
    print("Value-neutral boundary flows: %s (base %.4f%%, start %.4f%%, end %.4f%%)"
          % (neutral, details["base_twr"] * 100,
             details["start_boundary_twr"] * 100,
             details["end_boundary_twr"] * 100))

    # Benchmark blending, drift and custodian reconciliation diagnostics.
    weights = {"equity": 0.6, "bond": 0.4}
    blended = blend_return(weights, {"equity": 0.10, "bond": 0.04})
    print("Blended benchmark (60%% equity, 40%% bonds): %.2f%%" % (blended * 100))
    for row in drift_report(weights, {"equity": 0.65, "bond": 0.35}):
        print("Drift: %s target %.0f%% actual %.0f%% drift %+.1fpp flagged: %s"
              % (row["sleeve"], row["target"] * 100, row["actual"] * 100,
                 row["drift"] * 100, row["flagged"]))
    for row in reconcile_values({"A": 1_000_000, "B": 500_000},
                                {"A": 999_000, "B": 500_000}):
        print("Reconcile %s: break %.2f (%.2f bps) -> %s"
              % (row["account"], row["break"], row["bps"], row["status"]))
    diagnosis = diagnose_deviation(blended, 0.081, definition_part=0.001,
                                   drift_part=0.003)
    print("Diagnosis: %s" % diagnosis["finding"])

    # Equity attribution and risk decomposition (synthetic two-sector book).
    attribution = brinson_attribution([
        {"sector": "Technology", "portfolio_weight": 0.7,
         "benchmark_weight": 0.6, "portfolio_return": 0.12,
         "benchmark_return": 0.10},
        {"sector": "Health Care", "portfolio_weight": 0.3,
         "benchmark_weight": 0.4, "portfolio_return": 0.03,
         "benchmark_return": 0.02},
    ])
    print("Brinson: excess %.2f%% = allocation %.2f%% + selection %.2f%% "
          "+ interaction %.2f%%"
          % (attribution["excess_return"] * 100,
             attribution["allocation"] * 100,
             attribution["selection"] * 100,
             attribution["interaction"] * 100))
    risk = risk_decomposition(
        [0.6, 0.4], [[1.0], [0.5]], [[0.04]], [0.01, 0.0225])
    print("Risk decomposition: vol %.2f%%, factor share %.1f%%, "
          "specific share %.1f%%"
          % (risk["total_volatility"] * 100, risk["factor_share"] * 100,
             risk["specific_share"] * 100))
    scored = stock_selection_scores([
        {"ticker": "AAA", "factors": {"value": 1.0, "momentum": 0.5}},
        {"ticker": "BBB", "factors": {"value": 0.0, "momentum": -0.5}},
        {"ticker": "CCC", "factors": {"value": -1.0, "momentum": 0.0}},
    ], {"value": 0.6, "momentum": 0.4})
    ic = information_coefficient([s for _, s in scored], [0.05, -0.02, 0.01])
    print("Stock-selection model: %s, information coefficient %.2f"
          % (", ".join("%s %.2f" % (t, s) for t, s in scored), ic))
    print("Tracking error: %.2f%%"
          % (tracking_error([0.1, -0.1], [[0.05, 0.02], [0.02, 0.0325]])
             * 100))


if __name__ == "__main__":
    main()
