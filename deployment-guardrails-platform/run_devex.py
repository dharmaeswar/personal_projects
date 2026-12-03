"""Demo: AI-assisted release investigation + shared context standards.

Seeds one blocked release and three repo context files, then prints
the investigation (likely cause, evidence, next steps, LLM prompt)
and the adoption report. Writes devex_report.json.

All data is synthetic and local. No model is called; the LLM prompt
is built, not sent.
"""

import json

from deployment_guardrails.context_standards import (
    adoption_report,
    check_context,
    generate_starter,
)
from deployment_guardrails.release_investigation import (
    investigate,
    render_investigation_md,
)

FAILED_RELEASE = {
    "release_id": "rel-2026-12-03-01",
    "service": "checkout-api",
    "version": "v2.4.1",
    "failed_gates": ["unit tests", "migration safety"],
    "log_lines": [
        "FAILED test_checkout_total (checkout.py:41)",
        "AssertionError: 12 != 13",
        "ALTER COLUMN price TYPE numeric(12,2) -- DROP COLUMN legacy_price",
        "migration check: DROP COLUMN is not additive",
    ],
}

CONTEXT_FILES = {
    "checkout-api": """# checkout-api

## Overview
Checkout service.

## Build
```bash
make build
```

## Test
```bash
pytest -q
```

## Deploy
```bash
make deploy
```

## Ownership
Owner: payments-team.
""",
    "search-api": """# search-api

## Overview
Search service.

## Build
```bash
make build
```

## Test
```bash
pytest -q
```
""",
    "billing-worker": """# billing-worker

## Overview
Billing worker. Calls legacy-billing for refunds.

## Build
```bash
make build
```

## Test
```bash
pytest -q
```

## Deploy
```bash
make deploy
```

## Ownership
Owner: billing-team.
""",
}


def main() -> None:
    inv = investigate(**FAILED_RELEASE)
    print(render_investigation_md(inv))
    print()
    print("LLM deep-dive prompt:")
    print(inv.llm_prompt)
    print()

    checks = [
        check_context(text, service, retired_names=["legacy-billing"])
        for service, text in CONTEXT_FILES.items()
    ]
    report = adoption_report(checks)
    print("Context-standards adoption:")
    for check in checks:
        print(f"  {check['service']}: {check['score']} ({check['verdict']})"
              + (f" missing {check['missing_sections']}" if check["missing_sections"] else "")
              + (f" stale {check['stale_refs']}" if check["stale_refs"] else ""))
    print(f"  Adoption: {report['passing_repos']}/{report['total_repos']} repos "
          f"({report['adoption_pct']}%), average score {report['average_score']}")

    starter = generate_starter("search-api", "search-team",
                               "make build", "pytest -q", "make deploy")
    print()
    print("Starter context file generated for search-api "
          f"(passes its own check: {check_context(starter, 'search-api')['verdict']})")

    with open("devex_report.json", "w", encoding="utf-8") as fh:
        json.dump({
            "investigation": {
                "release_id": inv.release_id,
                "service": inv.service,
                "version": inv.version,
                "cause": inv.cause,
                "confidence": inv.confidence,
                "evidence": inv.evidence,
                "next_steps": inv.next_steps,
                "minutes_saved": inv.minutes_saved,
                "toil_cut_pct": inv.toil_cut_pct,
            },
            "context_adoption": report,
            "checks": checks,
        }, fh, indent=2)
    print("Wrote devex_report.json")


if __name__ == "__main__":
    main()
