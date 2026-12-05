"""Demo: deliver a PDE pricing model from research to production.

- Registers a Crank-Nicolson PDE pricer as a model candidate.
- Runs the validation gates: repricing against closed-form
  Black-Scholes, Greeks sanity, and no-arbitrage stability.
- Promotes the candidate research -> validation -> sandbox ->
  production, printing the audit trail.
- Monitors live production outputs against the sandbox baseline and
  flags drift.

All data is synthetic. Pure standard library.

Usage:
    PYTHONPATH=. python3 run_delivery_demo.py
"""

from pricing_lib.model_delivery import (
    DeliveryPipeline,
    ModelCandidate,
    greeks_gate,
    monitor,
    reprice_gate,
    stability_gate,
)
from pricing_lib.pde import crank_nicolson_price
from pricing_lib.black_scholes import bs_price

CASES = [
    (100.0, 100.0, 1.0, 0.05, 0.20, "call"),
    (100.0, 95.0, 0.5, 0.05, 0.25, "put"),
    (100.0, 110.0, 2.0, 0.04, 0.22, "call"),
]


def _fd_greeks(S, K, T, r, sigma, option="call"):
    h = 0.5
    up = crank_nicolson_price(S + h, K, T, r, sigma, option)
    dn = crank_nicolson_price(S - h, K, T, r, sigma, option)
    mid = crank_nicolson_price(S, K, T, r, sigma, option)
    return {"delta": (up - dn) / (2 * h), "gamma": (up - 2 * mid + dn) / (h * h)}


def main():
    candidate = ModelCandidate(
        "cn-pde-pricer", "0.2.0", "quant-dev",
        lambda S, K, T, r, sigma, option="call": crank_nicolson_price(
            S, K, T, r, sigma, option),
        _fd_greeks,
    )
    gates = [
        reprice_gate(candidate, CASES, tolerance=0.10),
        greeks_gate(candidate, 100.0, 100.0, 1.0, 0.05, 0.20),
        stability_gate(candidate, [80.0, 90.0, 100.0, 110.0, 120.0],
                       100.0, 1.0, 0.05, 0.20),
    ]
    for gate in gates:
        print("gate %-10s %s — %s" % (gate.name, "PASS" if gate.passed else "FAIL", gate.detail))
    pipe = DeliveryPipeline(candidate)
    for _ in range(3):
        pipe.advance(gates)
        print("stage: %s" % pipe.stage)
    baseline = [bs_price(S, 100.0, 1.0, 0.05, 0.20) for S in (90.0, 100.0, 110.0)]
    live = [crank_nicolson_price(S, 100.0, 1.0, 0.05, 0.20) for S in (90.0, 100.0, 110.0)]
    result = monitor(baseline, live, threshold=0.10)
    print("monitoring: mean abs deviation %.4f, breaches %d, flagged %s"
          % (result["mean_abs_deviation"], result["breaches"], result["flagged"]))
    print("audit trail:")
    for entry in pipe.audit:
        print("  %-11s %-8s %s" % (entry.stage, entry.decision, entry.reason))


if __name__ == "__main__":
    main()
