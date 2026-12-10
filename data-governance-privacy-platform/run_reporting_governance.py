"""Demo: reporting-asset governance dashboard (synthetic data only)."""
import json

from governance.reporting_governance import run_reporting_governance

if __name__ == "__main__":
    report = run_reporting_governance()
    print(json.dumps(report, indent=2, sort_keys=True))
    with open("reporting_governance_report.json", "w") as f:
        json.dump(report, f, indent=2, sort_keys=True)
