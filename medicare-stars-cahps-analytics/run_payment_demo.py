"""Demo: synthetic Medicare/Medicaid payment-model analytics."""
from stars.payment_models import (
    difference_in_differences, generate_claims, generate_eligibility,
    load_warehouse, pmpm_trend, quality_metrics, roi_analysis,
    simulate_payment_scenario, trend_growth,
)


def main() -> None:
    elig = generate_eligibility()
    claims = generate_claims(elig)
    trend = pmpm_trend(load_warehouse(elig, claims))
    print("PMPM trend (synthetic, seeded):")
    for prog in ("Medicare", "Medicaid"):
        g = trend_growth(trend, prog)
        print(f"  {prog}: {g['first_half_pmpm']} -> {g['second_half_pmpm']} "
              f"({g['growth_pct']:+.2f}%)")
    did = difference_in_differences(trend)
    print(f"DiD effect: {did['did_pmpm']} PMPM "
          f"({did['did_pct_of_treated_pre']}% of treated pre)")
    roi = roi_analysis(did, treated_member_months_post=200 * 6,
                       program_cost=20000)
    print(f"ROI: gross {roi['gross_savings']}, net {roi['net_savings']}, "
          f"ratio {roi['roi_ratio']}")
    print("Quality:", quality_metrics(claims, elig))
    print("Simulation (5% savings):", simulate_payment_scenario(trend)[0])


if __name__ == "__main__":
    main()
