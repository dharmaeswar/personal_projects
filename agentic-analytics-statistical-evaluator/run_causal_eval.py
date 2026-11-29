"""Run the causal offline policy evaluation and write the report.

Usage: python run_causal_eval.py
Writes causal_eval_report.txt in this directory.
"""

from agentic_stats.causal import evaluate_policy


def main():
    result = evaluate_policy()
    lo, hi = result["ci_95"]
    lines = [
        "Causal offline policy evaluation (seeded synthetic data)",
        f"Logged rows: {result['n']}",
        "",
        "Logging policy (current agent routing):",
        f"  observed completion rate: {result['logging_policy_value']:.3f}",
        "",
        "Target policy (guided agent for complex tasks, quick answer else):",
        f"  IPW value:    {result['ipw_value']:.3f}",
        f"  Direct value: {result['direct_value']:.3f}",
        f"  Doubly-robust value: {result['dr_value']:.3f}",
        f"  DR improvement over logging: {result['dr_improvement']:+.3f}",
        f"  Bootstrap 95% CI on the improvement: ({lo:+.3f}, {hi:+.3f})",
        f"  Significant improvement: {result['significant']}",
        "",
        "Overlap diagnostic:",
        f"  min propensity: {result['overlap']['min_propensity']:.3f}",
        f"  max propensity: {result['overlap']['max_propensity']:.3f}",
        f"  clipped rows: {result['overlap']['clipped_rows']}",
        f"  effective sample size: {result['overlap']['effective_sample_size']:.1f}",
        f"  overlap OK: {result['overlap']['overlap_ok']}",
        "",
        "Non-deterministic workflow runs (25 repeats, 10% exploration):",
        f"  run mean: {result['run_mean']:.3f}, run std: {result['run_std']:.3f}",
        f"  runs beating the logging policy: "
        f"{result['runs_beating_logging']}/25",
        "",
        "Explainability — permutation importance (log-loss rise):",
    ]
    for feature, imp in result["permutation_importance"]:
        lines.append(f"  {feature}: {imp:.4f}")
    lines += [
        "",
        f"Verdict: {result['verdict']}",
    ]
    text = "\n".join(lines) + "\n"
    with open("causal_eval_report.txt", "w", encoding="utf-8") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
