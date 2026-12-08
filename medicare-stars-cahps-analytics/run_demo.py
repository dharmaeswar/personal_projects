"""End-to-end demo: plan star ratings, CAHPS composites, risk model, drivers."""
from stars.cahps import response_rate
from stars.data import generate_members, generate_plans
from stars.drivers import cahps_shortfalls, measure_shortfalls
from stars.measures import plan_stars
from stars.model import auc, predict_proba, train_logistic, train_test_split


def main() -> None:
    plans = generate_plans()
    print("Plan star ratings (synthetic, seeded):")
    for plan in plans:
        s = plan_stars(plan)
        rr = response_rate(plan["cahps_respondents"], plan["cahps_sampled"])
        print(
            f"  {s['contract']}: overall {s['overall_stars']} stars "
            f"(prior {s['prior_year_stars']}, improvement {s['improvement']:+.1f}), "
            f"CAHPS response rate {rr:.1f}%"
        )

    weakest = min(plans, key=lambda p: plan_stars(p)["overall_stars"])
    s = plan_stars(weakest)
    print(f"\nWeakest plan: {weakest['contract']} at {s['overall_stars']} stars")
    print("  Top measure shortfalls (stars left on the table):")
    for row in measure_shortfalls(weakest)[:3]:
        print(f"    {row['measure']}: {row['rate_pct']}% -> {row['stars']} stars, shortfall {row['shortfall']}")
    print("  Top CAHPS shortfalls:")
    for row in cahps_shortfalls(weakest)[:3]:
        print(f"    {row['composite']}: {row['score']} -> {row['stars']} stars, shortfall {row['shortfall']}")

    members = generate_members()
    train, test = train_test_split(members)
    model = train_logistic(train)
    scores = [predict_proba(model, m) for m in test]
    print(
        f"\nLow-CAHPS-rating risk model (logistic regression, {len(train)} train / "
        f"{len(test)} test): held-out AUC {auc(test, scores):.3f}"
    )
    print("  Feature weights (standardized):")
    for f, w in zip(model["features"], model["weights"]):
        print(f"    {f}: {w:+.3f}")


if __name__ == "__main__":
    main()
