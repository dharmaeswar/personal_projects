"""Payroll demo: generate synthetic pay periods, train the exception model,
evaluate it, and flag the records a payroll administrator should review.

All data is synthetic. No real employee or payroll data is used.
"""

from ml_platform.payroll_features import (
    flag_exceptions,
    generate_payroll_records,
    run_payroll_pipeline,
)


def main():
    model, metrics, _ = run_payroll_pipeline(n_train=2000, n_test=500, seed=42)
    print("Payroll exception model — held-out metrics (n=%d):" % metrics["n"])
    for key in ("accuracy", "precision", "recall", "auc"):
        print("  %s: %.4f" % (key, metrics[key]))

    raws = []
    for features, _ in generate_payroll_records(200, seed=123):
        raws.append(
            {
                "hours_worked": features["hours_worked"],
                "overtime_hours": features["overtime_share"]
                * features["hours_worked"],
                "hourly_rate": features["hourly_rate"],
                "prior_gross": 3200.0,
                "current_gross": 3200.0 * (1 + features["gross_variance"]),
                "deductions": 3200.0 * features["deduction_ratio"],
                "timecard_edits": features["timecard_edits"],
                "tenure_years": features["tenure_years"],
                "pay_period_days": 14,
            }
        )
    flagged = flag_exceptions(raws, model, threshold=0.8)
    print("Flagged %d of %d records for administrator review." % (len(flagged), len(raws)))
    for item in flagged[:5]:
        print(
            "  score %.3f — top reasons: %s"
            % (item["score"], ", ".join(item["top_reasons"]))
        )


if __name__ == "__main__":
    main()
