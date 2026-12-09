"""Operational readiness and staged rollout for Cortex Tools.

Senior-scope layer on top of the Cortex registry: the team does not ship a
tool to prod because the code exists — it ships because a checklist is
green and the rollout moves through stages with gates. This module models
that discipline in deterministic, testable form:

- Readiness gates: named checks (tests green, error budget intact,
  versioned contract, authorization coverage, docs present) evaluated to a
  pass/fail report with a reason for every failure. A gate can be required
  or advisory; a failed required gate blocks promotion.
- Error budget: the registry's own per-tool error rates are checked
  against a budget (default 1%), so a tool that is failing in canary
  cannot be promoted on a hunch.
- Staged rollout: dev -> staging -> canary -> prod. Each stage names the
  gates it requires; advancing records the stage, the gates evaluated, and
  the reason if it was refused. A rollback moves back one stage and is
  always allowed.

All inputs are plain values or the registry's Metrics object; no network
calls, no model calls, no credentials. Python standard library only.
"""

STAGES = ("dev", "staging", "canary", "prod")

# Gates each stage requires before a tool may move into it. dev needs
# nothing beyond existing; staging needs tests and a versioned contract;
# canary adds the error budget; prod needs the full set, including docs.
STAGE_GATES = {
    "dev": (),
    "staging": ("tests_passing", "versioned_contract"),
    "canary": ("tests_passing", "versioned_contract", "error_budget"),
    "prod": ("tests_passing", "versioned_contract", "error_budget",
             "authz_coverage", "docs_present"),
}

DEFAULT_ERROR_BUDGET = 0.01  # 1% of calls may fail before promotion stops


class GateResult:
    """One evaluated gate: name, whether it passed, whether it is
    required for the target stage, and a plain-language detail."""

    def __init__(self, name, passed, required, detail=""):
        self.name = name
        self.passed = bool(passed)
        self.required = bool(required)
        self.detail = detail

    def to_dict(self):
        return {"name": self.name, "passed": self.passed,
                "required": self.required, "detail": self.detail}


class ReadinessReport:
    """The outcome of evaluating gates for a promotion: ready only when
    every required gate passed. Advisory failures are listed, not hidden."""

    def __init__(self, target_stage, gates):
        self.target_stage = target_stage
        self.gates = list(gates)
        self.ready = all(g.passed for g in self.gates if g.required)
        self.blockers = [g.name for g in self.gates
                         if g.required and not g.passed]
        self.advisory_failures = [g.name for g in self.gates
                                  if not g.required and not g.passed]

    def to_dict(self):
        return {"target_stage": self.target_stage, "ready": self.ready,
                "blockers": list(self.blockers),
                "advisory_failures": list(self.advisory_failures),
                "gates": [g.to_dict() for g in self.gates]}


def error_budget_ok(metrics, tool_name, budget=DEFAULT_ERROR_BUDGET):
    """True when the tool's observed error rate is within budget. A tool
    with no calls yet passes: there is no evidence it is failing."""
    if metrics is None:
        return True, "no metrics recorded"
    rate = metrics.error_rate(tool_name)
    return rate <= budget, "error rate %.3f vs budget %.3f" % (rate, budget)


def evaluate_gates(gate_values, target_stage):
    """Evaluate gates for a promotion to target_stage.

    gate_values maps gate name -> (passed, detail). Gates the stage
    requires but the caller did not supply count as failed, with the
    reason stated, so a missing check can never silently pass."""
    required = set(STAGE_GATES.get(target_stage, ()))
    gates = []
    for name in sorted(set(gate_values) | required):
        passed, detail = gate_values.get(name, (False, "gate not evaluated"))
        gates.append(GateResult(name, passed, name in required, detail))
    return ReadinessReport(target_stage, gates)


class Rollout:
    """A staged rollout for one tool version: dev -> staging -> canary
    -> prod, with a readiness report recorded at every attempted move."""

    def __init__(self, tool_name, stage="dev"):
        if stage not in STAGES:
            raise ValueError("unknown stage: %s" % stage)
        self.tool_name = tool_name
        self.stage = stage
        self.history = []  # [{"stage": ..., "ready": ..., "blockers": [...]}]

    def next_stage(self):
        index = STAGES.index(self.stage)
        return STAGES[index + 1] if index + 1 < len(STAGES) else None

    def advance(self, gate_values, metrics=None):
        """Try to move to the next stage. Returns the ReadinessReport.
        The stage only changes when the report is ready."""
        target = self.next_stage()
        if target is None:
            report = ReadinessReport(self.stage, [])
            self.history.append({"stage": self.stage, "ready": True,
                                 "blockers": [], "detail": "already in prod"})
            return report
        values = dict(gate_values)
        if "error_budget" in STAGE_GATES[target] and metrics is not None:
            # The registry's observed error rate is the source of truth:
            # it overrides any caller-supplied error_budget value.
            passed, detail = error_budget_ok(metrics, self.tool_name)
            values["error_budget"] = (passed, detail)
        elif "error_budget" in STAGE_GATES[target]:
            passed, detail = error_budget_ok(metrics, self.tool_name)
            values.setdefault("error_budget", (passed, detail))
        report = evaluate_gates(values, target)
        self.history.append({"stage": target, "ready": report.ready,
                             "blockers": list(report.blockers),
                             "detail": "promoted" if report.ready
                             else "blocked: %s" % ", ".join(report.blockers)})
        if report.ready:
            self.stage = target
        return report

    def rollback(self):
        """Move back one stage. Always allowed: a bad rollout must be
        reversible without passing gates."""
        index = STAGES.index(self.stage)
        if index == 0:
            return self.stage
        self.stage = STAGES[index - 1]
        self.history.append({"stage": self.stage, "ready": True,
                             "blockers": [], "detail": "rolled back"})
        return self.stage

    def to_dict(self):
        return {"tool": self.tool_name, "stage": self.stage,
                "history": list(self.history)}
