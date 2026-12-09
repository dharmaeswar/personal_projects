"""Demo CLI for the database-to-deployment pipeline.

Examples:
    python run_model_deploy.py
    python run_model_deploy.py --patients 400
"""

import argparse
import json
import sys

from clinical_agent.model_deploy import run_deployment_pipeline


def main(argv=None):
    parser = argparse.ArgumentParser(description="Clinical model deployment pipeline")
    parser.add_argument("--patients", type=int, default=400)
    args = parser.parse_args(argv)

    card = run_deployment_pipeline(n=args.patients)
    gate = card["gate"]
    print(f"Gate verdict: {gate['verdict']}")
    for reason in gate["reasons"]:
        print(f"  - {reason}")
    for name, metrics in card["models"].items():
        print(f"{name}: {metrics}")
    ts = card["time_series"]
    print(
        f"time series: MAPE {ts['mape']:.3f}, trend "
        f"{ts['trend_per_month']} visits/month, next 3 months "
        f"{ts['forecast_next_months']}"
    )
    print(json.dumps(card, indent=2))
    return 0 if gate["verdict"] == "DEPLOY" else 1


if __name__ == "__main__":
    sys.exit(main())
