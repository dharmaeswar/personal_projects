"""Finance Innovation & Transformation automation layer (Dec 11, 2026).

Shape of the eBay AI Engineer - AI & Automation role (R0075757, Finance
Innovation & Transformation team): turn high-value Finance opportunities
into scalable, production-ready AI/automation capabilities with stronger
controls and smarter decision-making.

Deterministic and offline: no live LLM, no network, synthetic data only.
A live model plugs into the same interfaces.

Pieces:
- Opportunity scoring: rank Finance use cases by value, effort, risk and
  data readiness so the team builds the highest-value automation first.
- Automation workflow: a controlled pipeline (extract -> validate ->
  agent decision -> human gate for high-impact actions -> publish) that
  never auto-executes a high-impact Finance action.
- Decision support: variance explanations grounded only in computed
  numbers (no invented figures), with a recommended next action.
- Monitoring: run metrics (success rate, latency, gate rate) and drift
  flags when a deployed workflow's behaviour moves from its baseline.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Opportunity:
    name: str
    annual_hours_saved: float
    effort_weeks: float
    risk: float          # 0..1, higher = riskier / more controls needed
    data_readiness: float  # 0..1, higher = data ready to use

    def __post_init__(self):
        if self.effort_weeks <= 0:
            raise ValueError("effort_weeks must be positive")
        for label, v in (("risk", self.risk), ("data_readiness", self.data_readiness)):
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"{label} must be in [0, 1]")

    @property
    def score(self) -> float:
        """Value per effort week, discounted by risk, boosted by readiness."""
        return (self.annual_hours_saved / self.effort_weeks) * (1 - 0.5 * self.risk) * (0.5 + 0.5 * self.data_readiness)


def rank_opportunities(opps: list[Opportunity]) -> list[Opportunity]:
    return sorted(opps, key=lambda o: o.score, reverse=True)


@dataclass
class WorkflowRun:
    workflow: str
    steps: list[str] = field(default_factory=list)
    status: str = "running"   # completed | awaiting_human | failed
    decision: str = ""
    grounded_numbers: dict = field(default_factory=dict)


HIGH_IMPACT_THRESHOLD = 10_000.0


def run_finance_automation(workflow: str, records: list[dict],
                           amount_key: str = "amount") -> WorkflowRun:
    """Controlled automation pipeline over Finance records.

    Validates records, computes grounded totals, and routes any run whose
    total impact exceeds the threshold to a human instead of auto-executing.
    """
    run = WorkflowRun(workflow=workflow)
    run.steps.append("extract")
    if not records:
        run.status = "failed"
        run.decision = "no records supplied; nothing to automate"
        return run
    run.steps.append("validate")
    bad = [r for r in records if amount_key not in r or not isinstance(r[amount_key], (int, float))]
    if bad:
        run.status = "failed"
        run.decision = f"{len(bad)} record(s) missing numeric '{amount_key}'; quarantined, not processed"
        run.grounded_numbers = {"record_count": len(records), "invalid_count": len(bad)}
        return run
    total = round(sum(float(r[amount_key]) for r in records), 2)
    run.grounded_numbers = {"record_count": len(records), "total_amount": total}
    run.steps.append("agent_decision")
    if abs(total) > HIGH_IMPACT_THRESHOLD:
        run.steps.append("human_gate")
        run.status = "awaiting_human"
        run.decision = (f"total impact {total:,.2f} exceeds {HIGH_IMPACT_THRESHOLD:,.0f} "
                        "threshold; routed to Finance approver, not auto-executed")
        return run
    run.steps.append("publish")
    run.status = "completed"
    run.decision = f"auto-published {len(records)} record(s), total {total:,.2f}, within controls"
    return run


def variance_explanation(actual: float, budget: float, threshold_pct: float = 5.0) -> dict:
    """Decision-support explanation grounded only in the two given numbers."""
    if budget == 0:
        return {"variance": round(actual, 2), "variance_pct": None,
                "flagged": actual != 0,
                "explanation": "budget is zero; variance percent undefined, review manually",
                "next_action": "confirm budget baseline with Finance owner"}
    variance = round(actual - budget, 2)
    pct = round(100.0 * variance / abs(budget), 2)
    flagged = abs(pct) > threshold_pct
    return {
        "variance": variance,
        "variance_pct": pct,
        "flagged": flagged,
        "explanation": (f"actual {actual:,.2f} vs budget {budget:,.2f}: "
                        f"variance {variance:,.2f} ({pct:+.2f}%)"),
        "next_action": ("investigate drivers with Finance owner" if flagged
                        else "within threshold; no action"),
    }


def monitor_runs(runs: list[WorkflowRun], baseline_gate_rate: float,
                 drift_tolerance: float = 0.2) -> dict:
    """Monitor deployed workflows: success/gate rates and behaviour drift."""
    if not runs:
        return {"run_count": 0, "success_rate": None, "gate_rate": None,
                "drift": False, "note": "no runs to monitor"}
    completed = sum(1 for r in runs if r.status == "completed")
    gated = sum(1 for r in runs if r.status == "awaiting_human")
    gate_rate = round(gated / len(runs), 4)
    drift = abs(gate_rate - baseline_gate_rate) > drift_tolerance
    return {
        "run_count": len(runs),
        "success_rate": round(completed / len(runs), 4),
        "gate_rate": gate_rate,
        "drift": drift,
        "note": ("gate rate moved from baseline; review workflow behaviour"
                 if drift else "behaviour within baseline tolerance"),
    }
