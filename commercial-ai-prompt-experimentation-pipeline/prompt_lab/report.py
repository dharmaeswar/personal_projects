"""Executive dashboard report: markdown + CSV from experiment results."""


def dashboard_markdown(results, gate, portfolio, recon, loaded, quarantined):
    lines = ["# Commercial AI/ML — Prompt Experimentation Dashboard",
             "",
             "## Experiment results (mean score / grounded rate)",
             "",
             "| Variant | Context | n | Mean score | Grounded rate |",
             "|---|---|---:|---:|---:|"]
    for (variant, context), r in sorted(results.items()):
        lines.append(f"| {variant} | {context} | {r['n']} | {r['mean_score']:.4f} | {r['grounded_rate']:.4f} |")
    lines += ["",
              "## Change gate",
              "",
              f"- Winner: **{gate['winner'][0]} / {gate['winner'][1]}**",
              f"- Mean gain over baseline: {gate['mean_gain']}",
              f"- 95% CI: [{gate['ci'][0]}, {gate['ci'][1]}]",
              f"- Gate: **{'PASS' if gate['gate_pass'] else 'FAIL'}** — {gate['reason']}",
              "",
              "## Portfolio metrics",
              "",
              "| Use case | Mean score | Grounded rate | Winner cell | Gate |",
              "|---|---:|---:|---|---|"]
    for row in portfolio:
        lines.append(f"| {row['use_case']} | {row['mean_score']:.4f} | {row['grounded_rate']:.4f} | "
                     f"{row['winner_cell']} | {row['gate']} |")
    lines += ["",
              "## Data pipeline",
              "",
              f"- Loaded: {loaded}",
              f"- Quarantined: {quarantined}",
              ""]
    for c in recon:
        lines.append(f"- {c['check']}: {c['status']} ({c['detail']})")
    lines.append("")
    return "\n".join(lines)


def portfolio_csv(portfolio):
    lines = ["use_case,mean_score,grounded_rate,winner_cell,gate"]
    for row in portfolio:
        lines.append(f"{row['use_case']},{row['mean_score']},{row['grounded_rate']},"
                     f"\"{row['winner_cell']}\",{row['gate']}")
    return "\n".join(lines) + "\n"
