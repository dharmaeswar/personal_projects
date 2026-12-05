"""Model validation report for the agency MBS / OAS model.

This is the document a Model Validation Group produces for a securitized
products model: an independent challenge of the pricing model used for
Agency mortgage pass-throughs, covering conceptual soundness, calibration
accuracy, sensitivity to assumptions, performance stability, and outcomes
— with findings, a fit-for-use verdict, and a risk-based list of the
model's limitations.

Checks run here:

- **OAS round-trip** — solve OAS to a market price, reprice with that
  spread, and confirm the model reprices the market price.
- **Hull-White calibration** — the analytic zero-bond price at t = 0 must
  reproduce the input curve's discount factors exactly; any gap is a
  calibration failure.
- **Prepayment validation battery** (`prepay_validation.validate_model`) —
  incentive-response monotonicity, seasoning ramp, burnout decay, CPR
  bounds, and a forecast-vs-actual backtest when history is supplied.
- **Sensitivity to assumptions** — static price and OAS across PSA speeds,
  Monte Carlo price across Hull-White volatilities, and static price
  across parallel rate shifts. Directions are checked, not just levels:
  a premium pool must lose value as prepayments speed up, and a higher
  volatility must lower the price because the borrower's prepayment
  option is worth more.
- **Performance stability** — Monte Carlo price across seeds at a fixed
  path count; the seed-to-seed range must stay small.
- **Risk sanity** — effective duration positive and bounded, and scenario
  prices moving the right way when rates move.

All inputs are synthetic; nothing here is a claim about any real pool,
deal, or market price.
"""

from __future__ import annotations

import json

import numpy as np

from .analytics import effective_duration_convexity, scenario_prices
from .mbs import mc_price, solve_oas, static_price
from .prepay_validation import validate_model

# Tolerances for the validation verdicts.
MAX_OAS_REPRICE_ERROR = 0.01      # per 100 of face
MAX_HW_CALIBRATION_ERROR = 1e-6   # price units; the fit is exact by construction
MAX_MC_SEED_RANGE = 0.50          # per 100 of face, at 200 paths
MAX_DURATION = 15.0               # years; a 30y pass-through cannot exceed this


def oas_roundtrip(pool, curve, target_price: float) -> dict:
    """Solve OAS to ``target_price`` and reprice with it."""
    oas = solve_oas(pool, curve, target_price)
    repriced = static_price(pool, curve, oas)
    return {
        "target_price": float(target_price),
        "oas_bp": float(oas * 1e4),
        "repriced_price": float(repriced),
        "error": float(abs(repriced - target_price)),
        "passed": bool(abs(repriced - target_price) <= MAX_OAS_REPRICE_ERROR),
    }


def hw_calibration_error(model, tenors=(1.0, 2.0, 5.0, 10.0, 20.0, 30.0)) -> dict:
    """Max |analytic bond price - curve discount factor| at t = 0."""
    r0 = model.short_rate_at_zero()
    errors = []
    for tenor in tenors:
        bond = model.bond_price(0.0, float(tenor), r0)
        df = float(model.curve.discount(float(tenor)))
        errors.append(abs(bond - df))
    worst = float(max(errors))
    return {
        "tenors": [float(t) for t in tenors],
        "max_error": worst,
        "passed": bool(worst <= MAX_HW_CALIBRATION_ERROR),
    }


def sensitivity_table(pool, curve, model, target_price: float,
                      n_paths: int = 200, seed: int = 11) -> dict:
    """Price / OAS sensitivity to PSA speed, vol, and parallel rate shifts."""
    psa_rows = []
    for psa in (50.0, 100.0, 200.0):
        p = type(pool)(balance=pool.balance, wac=pool.wac,
                       net_coupon=pool.net_coupon, wam_months=pool.wam_months,
                       psa=psa)
        psa_rows.append({
            "psa": psa,
            "static_price": float(static_price(p, curve)),
            "oas_bp": float(solve_oas(p, curve, target_price) * 1e4),
        })
    vol_rows = []
    for sigma in (0.005, 0.008, 0.012):
        m = type(model)(curve, a=model.a, sigma=sigma)
        vol_rows.append({
            "sigma": sigma,
            "mc_price": float(mc_price(pool, m, n_paths=n_paths, seed=seed)),
        })
    scenarios = scenario_prices(pool, curve, {"down_100bp": -0.01, "up_100bp": 0.01})
    return {
        "psa": psa_rows,
        "volatility": vol_rows,
        "rate_scenarios": {k: float(v) for k, v in scenarios.items()},
    }


def mc_stability(pool, model, seeds=(11, 22, 33), n_paths: int = 200) -> dict:
    """Monte Carlo price across seeds; the range must stay small."""
    prices = [float(mc_price(pool, model, n_paths=n_paths, seed=s)) for s in seeds]
    span = max(prices) - min(prices)
    return {
        "seeds": list(seeds),
        "prices": prices,
        "range": float(span),
        "passed": bool(span <= MAX_MC_SEED_RANGE),
    }


LIMITATIONS = [
    "One-factor Hull-White: a single factor drives the whole curve, so "
    "twists and other non-parallel curve moves are not represented; rate "
    "scenarios here are parallel shifts only.",
    "No stochastic volatility: the volatility parameter is constant, so "
    "vol-of-vol and smile effects in rates are absent.",
    "Prepayment is a PSA benchmark plus a refinancing incentive, not a "
    "loan-level econometric model: no burnout or turnover in pricing, no "
    "loan attributes (LTV, FICO, loan size), and no mortgage credit or "
    "default modelling.",
    "The prevailing mortgage rate is the 10-year zero rate plus a fixed "
    "170bp spread; spread risk itself is not modelled.",
    "Pass-through only: no tranches, no priority of payments, no OC/IC "
    "tests, and no deal-document terms — see structured-finance-cashflow-"
    "model in this repo for the waterfall side.",
    "Monte Carlo uses 200 paths in the standard run, so a sampling error "
    "of a few tenths of a point remains; the seed-stability check bounds "
    "it rather than removing it.",
]


def validate_pool(pool, curve, model, target_price: float,
                  forecast_cpr: list[float] | None = None,
                  actual_cpr: list[float] | None = None,
                  n_paths: int = 200, seed: int = 11) -> dict:
    """Run the full validation battery; return findings, tables, verdict."""
    findings: list[dict] = []

    # 1. OAS round-trip.
    rt = oas_roundtrip(pool, curve, target_price)
    findings.append({
        "check": "OAS reprices the market price",
        "passed": rt["passed"],
        "detail": f"OAS {rt['oas_bp']:.1f} bp; repriced {rt['repriced_price']:.4f} "
                  f"vs target {rt['target_price']:.2f} (error {rt['error']:.2e})",
    })

    # 2. Hull-White calibration.
    cal = hw_calibration_error(model)
    findings.append({
        "check": "Hull-White analytic bonds reproduce the input curve",
        "passed": cal["passed"],
        "detail": f"max error {cal['max_error']:.2e} over tenors "
                  f"{[int(t) for t in cal['tenors']]}y",
    })

    # 3. Prepayment validation battery.
    prepay = validate_model(pool.wac, float(curve.zero_rate(10.0)) + 0.0170,
                            psa=pool.psa, forecast_cpr=forecast_cpr,
                            actual_cpr=actual_cpr)
    for f in prepay["findings"]:
        findings.append({"check": f"prepayment: {f['check']}",
                         "passed": f["passed"], "detail": f["detail"]})

    # 4. Sensitivity directions.
    sens = sensitivity_table(pool, curve, model, target_price,
                             n_paths=n_paths, seed=seed)
    psa_prices = [row["static_price"] for row in sens["psa"]]
    psa_ok = psa_prices == sorted(psa_prices, reverse=True)
    findings.append({
        "check": "static price falls as PSA speed rises (premium pool)",
        "passed": psa_ok,
        "detail": "PSA 50/100/200 prices: "
                  + ", ".join(f"{p:.4f}" for p in psa_prices),
    })
    vol_prices = [row["mc_price"] for row in sens["volatility"]]
    vol_ok = vol_prices == sorted(vol_prices, reverse=True)
    findings.append({
        "check": "Monte Carlo price falls as rate volatility rises",
        "passed": vol_ok,
        "detail": "sigma 0.005/0.008/0.012 prices: "
                  + ", ".join(f"{p:.4f}" for p in vol_prices),
    })
    scen = sens["rate_scenarios"]
    scen_ok = scen["down_100bp"] > scen["base"] > scen["up_100bp"]
    findings.append({
        "check": "price rises when rates fall, falls when rates rise",
        "passed": scen_ok,
        "detail": f"down 100bp {scen['down_100bp']:.4f}, base {scen['base']:.4f}, "
                  f"up 100bp {scen['up_100bp']:.4f}",
    })

    # 5. Monte Carlo stability across seeds.
    stab = mc_stability(pool, model, n_paths=n_paths)
    findings.append({
        "check": "Monte Carlo price stable across seeds",
        "passed": stab["passed"],
        "detail": f"prices {[round(p, 4) for p in stab['prices']]}, "
                  f"range {stab['range']:.4f} (limit {MAX_MC_SEED_RANGE})",
    })

    # 6. Risk sanity: effective duration positive and bounded.
    duration, convexity = effective_duration_convexity(pool, curve)
    dur_ok = 0.0 < duration < MAX_DURATION and np.isfinite(convexity)
    findings.append({
        "check": "effective duration positive and bounded",
        "passed": bool(dur_ok),
        "detail": f"duration {duration:.3f}, convexity {convexity:.3f}",
    })

    passed = sum(1 for f in findings if f["passed"])
    return {
        "pool": {"balance": pool.balance, "wac": pool.wac,
                 "net_coupon": pool.net_coupon, "wam_months": pool.wam_months,
                 "psa": pool.psa},
        "target_price": float(target_price),
        "oas_roundtrip": rt,
        "hw_calibration": cal,
        "sensitivity": sens,
        "mc_stability": stab,
        "duration": float(duration),
        "convexity": float(convexity),
        "findings": findings,
        "passed": passed,
        "failed": len(findings) - passed,
        "limitations": list(LIMITATIONS),
        "fit_for_use": passed == len(findings),
    }


def render_report(result: dict) -> str:
    """Plain-text validation report, the documentation the role produces."""
    lines = [
        "MODEL VALIDATION REPORT — Agency MBS / OAS Model",
        "=" * 55,
        "",
        "Scope: independent validation of the agency pass-through pricing",
        "model (Nelson-Siegel/Svensson curve, Hull-White one-factor rates,",
        "PSA + incentive prepayment, static and Monte Carlo OAS). All inputs",
        "are synthetic; this validates the model, not any real pool.",
        "",
        f"Pool: ${result['pool']['balance']:,.0f}, WAC {result['pool']['wac']:.2%}, "
        f"net {result['pool']['net_coupon']:.2%}, WAM {result['pool']['wam_months']}m, "
        f"{result['pool']['psa']:.0f} PSA",
        f"Target market price: {result['target_price']:.2f} per 100",
        f"OAS: {result['oas_roundtrip']['oas_bp']:.1f} bp",
        f"Effective duration: {result['duration']:.3f}, "
        f"convexity: {result['convexity']:.3f}",
        "",
        "FINDINGS",
        "-" * 55,
    ]
    for f in result["findings"]:
        mark = "PASS" if f["passed"] else "FAIL"
        lines.append(f"[{mark}] {f['check']}")
        lines.append(f"      {f['detail']}")
    lines += [
        "",
        f"Result: {result['passed']} passed, {result['failed']} failed.",
        f"Verdict: {'FIT FOR USE' if result['fit_for_use'] else 'NOT FIT FOR USE — see failed findings'}",
        "",
        "SENSITIVITY — PSA SPEED (static price / OAS to target)",
        "-" * 55,
    ]
    for row in result["sensitivity"]["psa"]:
        lines.append(f"  PSA {row['psa']:.0f}: price {row['static_price']:.4f}, "
                     f"OAS {row['oas_bp']:.1f} bp")
    lines.append("")
    lines.append("SENSITIVITY — RATE VOLATILITY (Monte Carlo price, 200 paths)")
    lines.append("-" * 55)
    for row in result["sensitivity"]["volatility"]:
        lines.append(f"  sigma {row['sigma']:.3f}: price {row['mc_price']:.4f}")
    lines.append("")
    lines.append("LIMITATIONS AND MODEL RISK (risk-based assessment)")
    lines.append("-" * 55)
    for item in result["limitations"]:
        lines.append(f"  - {item}")
    return "\n".join(lines) + "\n"


def write_report(result: dict, path: str) -> dict:
    """Write the text report and a JSON twin; return both paths."""
    text_path = path if path.endswith(".txt") else path + ".txt"
    json_path = text_path[:-4] + ".json"
    with open(text_path, "w", encoding="utf-8") as fh:
        fh.write(render_report(result))
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    return {"text": text_path, "json": json_path}
