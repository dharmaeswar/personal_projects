"""Commercial AI Prompt Experimentation Pipeline — demo entry point.

Seeds synthetic commercial data, runs the ingest -> mart -> prompt
experiment -> portfolio dashboard pipeline, and prints the outcome.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from prompt_lab.pipeline import run

if __name__ == "__main__":
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    result = run(out_dir)
    print("Loaded:", result["loaded"])
    print("Quarantined:", result["quarantined"])
    for check in result["recon"]:
        print(f"Reconciliation {check['check']}: {check['status']} ({check['detail']})")
    print("Mart rows:", result["mart_rows"])
    for (variant, context), r in sorted(result["results"].items()):
        print(f"{variant:16s} {context:8s} n={r['n']} mean={r['mean_score']:.4f} grounded={r['grounded_rate']:.4f}")
    gate = result["gate"]
    print(f"Winner: {gate['winner'][0]} / {gate['winner'][1]} "
          f"(gain {gate['mean_gain']}, CI {gate['ci']}, gate {'PASS' if gate['gate_pass'] else 'FAIL'})")
    for row in result["portfolio"]:
        print(f"Portfolio {row['use_case']}: mean={row['mean_score']:.4f} "
              f"grounded={row['grounded_rate']:.4f} gate={row['gate']}")
    print("Registry entries:", result["registry_entries"])
