"""Demo: ongoing monitoring of validated pricing models.

Generates seeded synthetic baseline outputs (recorded at validation time)
and current outputs for three models — rates, FX, equity — where the FX
model has drifted and the equity model has drifted badly, then prints the
drift verdicts and writes ``reports/monitoring.json``.

All data is synthetic and seeded (seed 42). Nothing here is a real model
output or production number.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from model_validation_suite.monitoring import monitor_models, monitoring_report

_PROJECT_ROOT = Path(__file__).resolve().parent


def _synthetic_outputs(seed: int = 42) -> tuple[dict, dict]:
    rng = random.Random(seed)
    baseline = {
        "rates": [rng.gauss(100.0, 2.0) for _ in range(500)],
        "fx": [rng.gauss(50.0, 1.5) for _ in range(500)],
        "equity": [rng.gauss(200.0, 5.0) for _ in range(500)],
    }
    current = {
        # Rates model is stable: same distribution.
        "rates": [rng.gauss(100.0, 2.0) for _ in range(500)],
        # FX model drifted mildly: mean moved by 0.3 standard deviations.
        "fx": [rng.gauss(50.45, 1.5) for _ in range(500)],
        # Equity model drifted badly: mean moved four standard deviations.
        "equity": [rng.gauss(220.0, 5.0) for _ in range(500)],
    }
    return baseline, current


def main() -> int:
    baseline, current = _synthetic_outputs()
    results = monitor_models(baseline, current)
    summary = monitoring_report(results)

    print("Model Monitoring — drift vs validation-time baseline")
    for name, verdict in results.items():
        print(f"  {name:<8} PSI={verdict['psi']:.4f}  KS={verdict['ks']:.4f}  {verdict['status']}")
    print(f"Models: {summary['models']}  Pass: {summary['pass']}  "
          f"Warn: {summary['warn']}  Breach: {summary['breach']}")

    out_dir = _PROJECT_ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"results": results, "summary": summary}
    (out_dir / "monitoring.json").write_text(json.dumps(payload, indent=2))
    print(f"Wrote {out_dir / 'monitoring.json'}")
    return 0 if summary["breach"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
