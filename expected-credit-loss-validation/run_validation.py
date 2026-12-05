"""Run the full validation: ECL staging/back-test plus rating validation.

Usage:  python3 run_validation.py
Writes validation_report.txt next to this script and prints a summary.
"""

from ecl_model import (
    STAGE_1,
    STAGE_2,
    STAGE_3,
    backtest,
    benchmark,
    classify_stage,
    ecl_cecl,
    ecl_ifrs9,
    monitoring_report,
    portfolio_ecl,
)
from multifamily import (
    generate_multifamily_portfolio,
    loan_ecl,
    multifamily_validation_report,
    simulate_portfolio_losses,
    simulate_realised_defaults,
)
from portfolio import generate_portfolio, simulate_realised_losses
from rating_model import (
    generate_wholesale_portfolio,
    rating_validation_report,
    simulate_defaults,
)


def main():
    loans = generate_portfolio(n=500, seed=42)
    realised = simulate_realised_losses(loans, seed=7)
    totals = portfolio_ecl(loans)
    test = backtest(loans, realised)
    bench = benchmark(loans, realised)
    monitor = monitoring_report(loans, realised)

    lines = [
        "EXPECTED CREDIT LOSS VALIDATION REPORT",
        "=====================================",
        "",
        f"Portfolio: {totals['total_loans']} loans, "
        f"total balance ${totals['total_balance']:,.2f}",
        "Stage counts: "
        f"Stage 1={totals['counts'][STAGE_1]}, "
        f"Stage 2={totals['counts'][STAGE_2]}, "
        f"Stage 3={totals['counts'][STAGE_3]}",
        "",
        "IFRS 9 ECL by stage:",
        f"  Stage 1 (12-month ECL):  ${totals['by_stage'][STAGE_1]:,.2f}",
        f"  Stage 2 (lifetime ECL):  ${totals['by_stage'][STAGE_2]:,.2f}",
        f"  Stage 3 (lifetime ECL):  ${totals['by_stage'][STAGE_3]:,.2f}",
        f"  IFRS 9 total ECL:        ${totals['ifrs9_total']:,.2f}",
        f"  CECL total ECL:          ${totals['cecl_total']:,.2f}",
        "",
        "Back-test (predicted IFRS 9 ECL vs realised losses):",
        f"  Predicted ECL:           ${test['predicted_ecl']:,.2f}",
        f"  Realised loss:           ${test['realised_loss']:,.2f}",
        f"  Coverage ratio:          {test['coverage_ratio']:.2f}",
        f"  MAE per loan:            ${test['mae_per_loan']:,.2f}",
        f"  Under-predicted loans:   {test['under_predicted_loans']}",
        f"  Breach:                  {test['breach']}",
        "",
        "Benchmark (primary PD model vs score-band challenger):",
        f"  Primary MAE:             ${bench['primary_mae']:,.2f}",
        f"  Challenger MAE:          ${bench['challenger_mae']:,.2f}",
        f"  Winner:                  {bench['winner']}",
        "",
        "Monitoring:",
        f"  Stage 2 share:           {monitor['stage2_share']:.1%}",
        f"  Stage 3 share:           {monitor['stage3_share']:.1%}",
        f"  Top-10 ECL share:        {monitor['top10_ecl_share']:.1%}",
        f"  Breach flags:            {len(monitor['flags'])}",
    ]
    for flag in monitor["flags"]:
        lines.append(f"    - {flag}")
    if not monitor["flags"]:
        lines.append("    - none")
    lines.append("")

    obligors = generate_wholesale_portfolio(n=300, seed=123)
    ob_defaults = simulate_defaults(obligors, seed=99)
    rating = rating_validation_report(obligors, ob_defaults)
    mig = rating["migration"]
    lines += [
        "WHOLESALE RATING MODEL VALIDATION",
        "=================================",
        "",
        f"Obligors: {rating['obligors']}, realised defaults: {rating['defaults']}",
        f"Accuracy ratio (Gini):   {rating['accuracy_ratio']:.2f} "
        f"(AUC {rating['auc']:.2f})",
        f"Grade distribution PSI:  {rating['psi']:.3f}",
        f"Top-10 exposure share:   {rating['concentration']['top10_share']:.1%}",
        f"Migration: unchanged {mig['unchanged_share']:.1%}, "
        f"upgraded {mig['upgraded_share']:.1%}, "
        f"downgraded {mig['downgraded_share']:.1%}, "
        f"multi-notch {mig['multi_notch_share']:.1%}",
        "",
        "Calibration by grade (predicted PD vs observed default rate):",
    ]
    for row in rating["calibration"]:
        lines.append(
            f"  Grade {row['grade']:>2}: n={row['obligors']:>3}, "
            f"PD {row['predicted_pd']:.2%}, observed "
            f"{row['observed_rate']:.2%}, z={row['z_score']:+.2f}, "
            f"{row['light']}"
        )
    lines += ["", f"Rating verdict: {rating['verdict']}", "Flags:"]
    for flag in rating["flags"]:
        lines.append(f"    - {flag}")
    if not rating["flags"]:
        lines.append("    - none")
    lines.append("")

    mf_loans = generate_multifamily_portfolio(n=200, seed=123)
    mf_losses = simulate_portfolio_losses(mf_loans, n_scenarios=2000, seed=99)
    mf_realised = simulate_realised_defaults(mf_loans, seed=7)
    mf = multifamily_validation_report(mf_loans, mf_losses, mf_realised)
    bench = mf["benchmark"]
    lines += [
        "MULTIFAMILY MORTGAGE CREDIT RISK VALIDATION",
        "===========================================",
        "",
        f"Loans: {mf['total_loans']}, total balance "
        f"${mf['total_balance']:,.2f}",
        f"Lifetime ECL (predicted):  ${mf['total_ecl']:,.2f}",
        f"Simulated expected loss:   ${mf['expected_loss']:,.2f}",
        f"Coverage ratio:            {mf['coverage_ratio']:.2f}",
        f"Economic capital (99.9%):  ${mf['economic_capital']:,.2f} "
        f"({mf['capital_ratio']:.1%} of balance)",
        f"Top-10 ECL share:          {mf['top10_ecl_share']:.1%}",
        f"ECL concentration (HHI):   {mf['hhi']:.3f}",
        f"Grade distribution:        "
        + ", ".join(
            f"grade {g}: {c}" for g, c in sorted(mf["grade_distribution"].items())
        ),
        "",
        "PD benchmark (primary DSCR+LTV vs DSCR-only challenger):",
        f"  Primary MAE:             {bench['primary_mae']:.3f}",
        f"  Challenger MAE:          {bench['challenger_mae']:.3f}",
        f"  Winner:                  {bench['winner']}",
        "",
        f"Multifamily verdict: {mf['verdict']}",
        "Flags:",
    ]
    for flag in mf["flags"]:
        lines.append(f"    - {flag}")
    if not mf["flags"]:
        lines.append("    - none")
    lines.append("")

    report = "\n".join(lines)
    with open("validation_report.txt", "w") as f:
        f.write(report)
    print(report)


if __name__ == "__main__":
    main()
