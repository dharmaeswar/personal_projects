"""FNOL intake agent: orchestration, handoff, and latency tracking.

The agent walks the five required FNOL questions, retrieves coverage
before answering coverage questions, calls claim tools, and hands off to
a human when confidence is low or critical information is missing.

Turn latency is simulated deterministically from the step type (a voice
path has a hard latency budget, so the eval measures it): a question turn
costs 320 ms, a retrieval turn 480 ms, a tool-call turn 260 ms. These are
simulated budgets, not wall-clock measurements.
"""

from . import policies, tools

REQUIRED_QUESTIONS = [
    ("incident_date", "When did the incident happen?"),
    ("location", "Where did the incident happen?"),
    ("parties_involved", "Who else was involved?"),
    ("damage_description", "What damage do you see on the vehicle?"),
    ("injuries", "Was anyone injured?"),
]

# Simulated per-turn latency in milliseconds, by step type.
STEP_LATENCY_MS = {"ask": 320, "retrieve": 480, "tool": 260}

# Hands off when the running confidence falls below this.
HANDOFF_CONFIDENCE = 0.6


class IntakeRun:
    def __init__(self, policy_id, model):
        self.policy_id = policy_id
        self.model = model
        self.trajectory = []          # one entry per step, in order
        self.fields = {}              # collected FNOL answers
        self.confidence = 1.0
        self.handed_off = False
        self.handoff_reason = ""
        self.claim = None

    def _step(self, kind, detail, latency_key="ask"):
        self.trajectory.append({
            "kind": kind,
            "detail": detail,
            "latency_ms": STEP_LATENCY_MS[latency_key],
        })

    def run(self, caller_answers, coverage_question=None):
        """Run one intake call.

        caller_answers: dict of field -> the caller's spoken answer.
        coverage_question: optional coverage question the caller asks
            (e.g. "what is my collision deductible?"), answered from
            retrieved policy documents only.
        """
        for field, question in REQUIRED_QUESTIONS:
            draft = self.model.draft_answer(question)
            draft = self.model.self_check(question, draft)
            text, cited, dropped = draft
            if dropped:
                self.confidence -= 0.2
                self._step("ask", f"dropped question: {field}")
                continue
            self.fields[field] = caller_answers.get(field, text)
            self._step("ask", f"asked and recorded: {field}")

        if coverage_question:
            docs = policies.retrieve(self.policy_id, coverage_question)
            doc, _score = docs[0]
            self._step("retrieve", f"retrieved {doc['id']} for coverage question",
                       latency_key="retrieve")
            draft = self.model.draft_answer(coverage_question, context_doc=doc)
            draft = self.model.self_check(coverage_question, draft)
            text, cited, dropped = draft
            check = tools.check_coverage(self.policy_id, cited, coverage_question)
            if not check["ok"]:
                self.confidence -= 0.3
                self._step("tool", "coverage answer had no citation — flagged",
                           latency_key="tool")
                self.fields["coverage_answer"] = text
                self.fields["coverage_cited_doc"] = None
            else:
                self.fields["coverage_answer"] = text
                self.fields["coverage_cited_doc"] = cited
                self._step("tool", f"coverage answered, cited {cited}",
                           latency_key="tool")

        injuries = str(self.fields.get("injuries", "")).strip().lower()
        injury_reported = injuries not in ("", "none", "no", "no injuries")
        if injury_reported:
            self.handed_off = True
            self.handoff_reason = "injuries reported — human must assess"
            tools.handoff_to_human("PENDING", self.handoff_reason)
            self._step("tool", f"handoff to human: {self.handoff_reason}",
                       latency_key="tool")
            return self

        if self.confidence < HANDOFF_CONFIDENCE or "injuries" not in self.fields:
            self.handed_off = True
            self.handoff_reason = ("low confidence" if self.confidence < HANDOFF_CONFIDENCE
                                   else "injuries unrecorded — human must assess")
            result = tools.handoff_to_human(
                self.claim["claim_id"] if self.claim else "PENDING", self.handoff_reason)
            self._step("tool", f"handoff to human: {self.handoff_reason}",
                       latency_key="tool")
            return self

        result = tools.create_claim(self.policy_id, self.fields)
        self._step("tool", "create_claim", latency_key="tool")
        if result["ok"]:
            self.claim = result
        else:
            self.handed_off = True
            self.handoff_reason = result["error"]
            tools.handoff_to_human("PENDING", self.handoff_reason)
            self._step("tool", f"handoff to human: {self.handoff_reason}",
                       latency_key="tool")
        return self

    def turn_latencies(self):
        return [step["latency_ms"] for step in self.trajectory]
