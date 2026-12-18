"""Equity valuation model validation across the model lifecycle.

Independent benchmarking of a production equity-option valuation model
against a Black-Scholes benchmark implementation, quantification of model
limitations as a reserve, spot/vol sensitivity of the valuation gap, and a
lifecycle review summary (approve / approve with restrictions / escalate)
for a validation report. Pure standard library; plain dicts in and out.
"""
from typing import Dict, Sequence

from .options import black_scholes_price, greeks


def benchmark_equity_book(contracts: Sequence[Dict],
                          tolerance: float = 0.05) -> Dict:
    """Compare production marks with independent Black-Scholes benchmarks.

    Each contract: spot, strike, rate, time_to_expiry, vol, option_type,
    production_price, quantity (default 1). A contract breaches when its
    relative gap vs the benchmark exceeds ``tolerance``. The model reserve
    is the sum over breaching contracts of |gap| * |quantity|.
    """
    if tolerance <= 0:
        raise ValueError("tolerance must be positive")
    if not contracts:
        raise ValueError("contracts must not be empty")
    results = []
    for i, c in enumerate(contracts):
        bench = black_scholes_price(c["spot"], c["strike"], c["rate"],
                                    c["time_to_expiry"], c["vol"],
                                    c.get("option_type", "call"))
        prod = float(c["production_price"])
        qty = float(c.get("quantity", 1))
        gap = prod - bench
        rel = abs(gap) / bench if bench else float("inf")
        results.append({
            "index": i,
            "option_type": c.get("option_type", "call"),
            "strike": c["strike"],
            "benchmark_price": round(bench, 4),
            "production_price": round(prod, 4),
            "gap": round(gap, 4),
            "relative_gap": round(rel, 4),
            "quantity": qty,
            "breach": rel > tolerance,
            "reserve": round(abs(gap) * abs(qty), 4) if rel > tolerance else 0.0,
        })
    breaches = [r for r in results if r["breach"]]
    return {
        "contracts": len(results),
        "breaches": len(breaches),
        "model_reserve": round(sum(r["reserve"] for r in results), 4),
        "max_relative_gap": max(r["relative_gap"] for r in results),
        "results": results,
    }


def gap_sensitivity(contract: Dict, spot_bumps=(-0.10, -0.05, 0.05, 0.10),
                    vol_bumps=(-0.05, 0.05)) -> Dict:
    """Bump-and-revalue the benchmark; report price and delta per scenario."""
    base = black_scholes_price(contract["spot"], contract["strike"],
                               contract["rate"], contract["time_to_expiry"],
                               contract["vol"],
                               contract.get("option_type", "call"))
    scenarios = []
    for b in spot_bumps:
        spot = contract["spot"] * (1 + b)
        price = black_scholes_price(spot, contract["strike"],
                                    contract["rate"],
                                    contract["time_to_expiry"],
                                    contract["vol"],
                                    contract.get("option_type", "call"))
        scenarios.append({"shock": f"spot {b:+.0%}",
                          "price": round(price, 4),
                          "change": round(price - base, 4)})
    for b in vol_bumps:
        vol = contract["vol"] + b
        if vol <= 0:
            continue
        price = black_scholes_price(contract["spot"], contract["strike"],
                                    contract["rate"],
                                    contract["time_to_expiry"], vol,
                                    contract.get("option_type", "call"))
        scenarios.append({"shock": f"vol {b:+.2f}",
                          "price": round(price, 4),
                          "change": round(price - base, 4)})
    g = greeks(contract["spot"], contract["strike"], contract["rate"],
               contract["time_to_expiry"], contract["vol"],
               contract.get("option_type", "call"))
    return {"base_price": round(base, 4),
            "delta": round(g["delta"], 4), "vega": round(g["vega"], 4),
            "scenarios": scenarios}


def lifecycle_review(contracts: Sequence[Dict], tolerance: float = 0.05,
                     escalate_share: float = 0.25) -> Dict:
    """Validation-report summary: verdict, limitations and mitigations.

    No breaches -> approve. Breaches in at most ``escalate_share`` of the
    book -> approve with restrictions (reserve + usage restriction on the
    breaching strikes). Above that -> escalate for approval breach.
    """
    book = benchmark_equity_book(contracts, tolerance)
    share = book["breaches"] / book["contracts"]
    if book["breaches"] == 0:
        verdict, actions = "approve", []
    elif share <= escalate_share:
        verdict = "approve_with_restrictions"
        actions = [
            f"hold model reserve of {book['model_reserve']}",
            "restrict use on breaching strikes pending remediation",
        ]
    else:
        verdict = "escalate"
        actions = [
            f"hold model reserve of {book['model_reserve']}",
            "escalate approval breach to model risk management",
        ]
    return {
        "verdict": verdict,
        "contracts": book["contracts"],
        "breaches": book["breaches"],
        "breach_share": round(share, 4),
        "model_reserve": book["model_reserve"],
        "max_relative_gap": book["max_relative_gap"],
        "mitigating_actions": actions,
    }
