"""End-to-end demo: validate the Specs CoreOS Audio chain (AEC + FIR +
48 kHz -> 16 kHz resample) against frame budgets and quality gates."""

import json
import sys

from audio_dsp.pipeline import load_scenarios, run_all


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "scenarios/specs-voice-call.json"
    result = run_all(load_scenarios(path))
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
