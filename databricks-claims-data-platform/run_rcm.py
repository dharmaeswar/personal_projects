"""Demo: weekly revenue-cycle report over seeded synthetic lab claims."""
import json

from claims_platform.rcm import seeded_claims, weekly_rcm_report

if __name__ == "__main__":
    report = weekly_rcm_report(seeded_claims())
    print(json.dumps(report, indent=2))
