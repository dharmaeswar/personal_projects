"""Finance / Middle Office business-systems analysis (Marathon Petroleum BSA update).

Synthetic, local-only model of BSA work: requirements traceability,
UAT test-case coordination, cost-benefit / ROI analysis, incident &
change (SDLC) workflow, and business-process measurement. No Marathon
system, ETRM, or real finance data is involved or claimed.
"""
from dataclasses import dataclass, field

@dataclass
class Requirement:
    req_id: str; title: str; stakeholder: str; priority: str = "medium"
    status: str = "draft"; test_cases: list = field(default_factory=list)
    def approve(self):
        if self.status != "draft": raise ValueError("only draft can be approved")
        self.status = "approved"
    def add_test(self, case_id, expected):
        if not case_id or not expected: raise ValueError("case_id and expected required")
        self.test_cases.append({"case_id": case_id, "expected": expected, "result": None})
    def record_result(self, case_id, passed):
        for t in self.test_cases:
            if t["case_id"] == case_id:
                t["result"] = bool(passed); return t
        raise KeyError(case_id)
    @property
    def uat_pass_rate(self):
        done = [t for t in self.test_cases if t["result"] is not None]
        return None if not done else sum(t["result"] for t in done) / len(done)

def traceability_matrix(reqs):
    """Rows linking requirement -> stakeholder -> UAT coverage; gaps flagged."""
    rows = []
    for r in reqs:
        rows.append({"req_id": r.req_id, "stakeholder": r.stakeholder,
                     "status": r.status, "tests": len(r.test_cases),
                     "uat_pass_rate": r.uat_pass_rate,
                     "gap": "no UAT test cases" if not r.test_cases else None})
    return rows

def cost_benefit(initial_cost, annual_benefit, annual_cost, years, discount=0.08):
    """NPV, ROI and payback for a proposed system enhancement."""
    if years <= 0 or initial_cost < 0: raise ValueError("invalid inputs")
    net = annual_benefit - annual_cost
    npv = -initial_cost + sum(net / (1 + discount) ** t for t in range(1, years + 1))
    roi = (net * years - initial_cost) / initial_cost if initial_cost else float("inf")
    payback = initial_cost / net if net > 0 else None
    return {"npv": round(npv, 2), "roi": round(roi, 4),
            "payback_years": None if payback is None else round(payback, 3),
            "recommend": npv > 0}

# Incident / Change / Problem workflow across SDLC stages
TRANSITIONS = {"new": {"triaged"}, "triaged": {"in_progress", "deferred"},
               "in_progress": {"in_uat", "triaged"}, "in_uat": {"released", "in_progress"},
               "released": {"closed"}, "deferred": {"triaged"}, "closed": set()}

@dataclass
class Ticket:
    ticket_id: str; kind: str; title: str; state: str = "new"; history: list = field(default_factory=list)
    def move(self, to, actor):
        if self.kind not in {"incident", "change", "problem"}: raise ValueError("bad kind")
        if to not in TRANSITIONS[self.state]: raise ValueError(f"{self.state}->{to} not allowed")
        self.history.append({"from": self.state, "to": to, "actor": actor}); self.state = to

def process_metrics(cycle_times_hours, target_hours):
    """Measure/analyze/control a business process against its target."""
    if not cycle_times_hours: raise ValueError("no observations")
    avg = sum(cycle_times_hours) / len(cycle_times_hours)
    within = sum(1 for t in cycle_times_hours if t <= target_hours) / len(cycle_times_hours)
    return {"n": len(cycle_times_hours), "avg_hours": round(avg, 2),
            "within_target_rate": round(within, 4), "improvement_needed": within < 0.9}
