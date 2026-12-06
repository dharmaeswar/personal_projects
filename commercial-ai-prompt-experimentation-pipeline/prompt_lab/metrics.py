"""Portfolio tracking: experiment registry + per-use-case metrics."""

import json
import os


def record_experiment(registry_path, entry):
    """Append one experiment entry to the JSON registry; return all entries."""
    entries = []
    if os.path.exists(registry_path):
        with open(registry_path) as f:
            entries = json.load(f)
    entries.append(entry)
    with open(registry_path, "w") as f:
        json.dump(entries, f, indent=2)
    return entries


def portfolio_metrics(results, gate):
    """Per-use-case metrics table from experiment results.

    Use cases here are the three commercial surfaces the prompts serve:
    call summaries, sample follow-ups, and territory briefs. Each maps to
    the experiment cells that serve it; the numbers below are the measured
    experiment outcomes, not invented targets.
    """
    winner = gate["winner"]
    rows = []
    for use_case, cells in [
            ("call summaries", [("structured", "full"), ("few-shot", "full")]),
            ("sample follow-ups", [("few-shot", "full"), ("chain-of-thought", "full")]),
            ("territory briefs", [("structured", "product"), ("few-shot", "product")]),
    ]:
        scored = [results[c] for c in cells if c in results]
        mean_score = round(sum(r["mean_score"] for r in scored) / len(scored), 4)
        grounded = round(sum(r["grounded_rate"] for r in scored) / len(scored), 4)
        rows.append({"use_case": use_case, "mean_score": mean_score,
                     "grounded_rate": grounded,
                     "winner_cell": f"{winner[0]} / {winner[1]}",
                     "gate": "PASS" if gate["gate_pass"] else "FAIL"})
    return rows
