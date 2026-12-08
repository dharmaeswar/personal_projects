"""Multi-step workflow orchestration.

A flow is a small state machine: ordered steps, each with a prompt, a
validator, and a handler that may call enterprise adapters. This mirrors the
workflow orchestration a CX Agent Studio agent runs — collect the claim
number, verify it belongs to the caller, fetch the status, and summarise —
with an explicit handoff step when the flow cannot finish on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .enterprise import EnterpriseClient, EnterpriseError


@dataclass
class FlowStep:
    name: str
    prompt: str
    # handler(state, user_input, client) -> (reply, done, state_updates)
    handler: object = None


@dataclass
class Flow:
    name: str
    steps: list[FlowStep]
    current: int = 0
    state: dict = field(default_factory=dict)

    @property
    def current_step(self) -> FlowStep | None:
        if self.current >= len(self.steps):
            return None
        return self.steps[self.current]

    @property
    def done(self) -> bool:
        return self.current >= len(self.steps)

    def advance(self, user_input: str, client: EnterpriseClient,
                member_id: str) -> tuple[str, bool]:
        """Run the current step. Returns (reply, flow_finished)."""
        step = self.current_step
        if step is None:
            return "That request is already complete.", True
        reply, finished, updates = step.handler(
            dict(self.state), user_input, client, member_id)
        self.state.update(updates)
        if not finished:
            return reply, False
        self.current += 1
        if self.current >= len(self.steps):
            return reply, True
        next_step = self.steps[self.current]
        if next_step.prompt:
            return reply + " " + next_step.prompt, False
        # The next step needs no input of its own (it reports on state),
        # so run it now instead of waiting for another turn.
        reply2, finished2 = self.advance("", client, member_id)
        return reply + " " + reply2, finished2


def _claim_number_step(state, user_input, client, member_id):
    text = user_input.strip().upper()
    if not text.startswith("CLM-"):
        return ("That does not look like a claim number — they start with "
                "CLM-, for example CLM-204118. Could you check and send it "
                "again?", False, {})
    try:
        claim = client.get_claim(text, member_id)
    except EnterpriseError as exc:
        return (str(exc) + " Please check the number and try again, or say "
                "'agent' to speak with someone.", False, {})
    return (f"Found it: {claim.service} on {claim.service_date}, billed "
            f"${claim.billed:.2f}.", True, {"claim": claim})


def _claim_status_step(state, user_input, client, member_id):
    claim = state["claim"]
    if claim.status == "paid":
        reply = (f"Your claim is paid — ${claim.paid_amount:.2f} was paid "
                 f"for {claim.service}.")
    elif claim.status == "approved":
        reply = (f"Your claim is approved — ${claim.paid_amount:.2f} will be "
                 f"paid for {claim.service}.")
    elif claim.status == "denied":
        reply = (f"Your claim for {claim.service} was denied. You can appeal "
                 "within 60 days — say 'agent' and I will connect you with "
                 "someone who can start the appeal.")
    elif claim.status == "in_review":
        reply = (f"Your claim for {claim.service} is still in review. "
                 "Most reviews finish within 14 days of the service date.")
    else:
        reply = (f"We received your claim for {claim.service} and it is "
                 "being processed.")
    return reply, True, {}


def build_claims_status_flow() -> Flow:
    """Flow: collect claim number -> report status (with denial handoff)."""
    return Flow(name="claims_status", steps=[
        FlowStep("collect_claim_number",
                 "What is the claim number? It starts with CLM-.",
                 _claim_number_step),
        FlowStep("report_status", "", _claim_status_step),
    ])


def build_billing_flow() -> Flow:
    """Flow: report the member's premium and deductible position."""
    def _report(state, user_input, client, member_id):
        try:
            bill = client.get_bill(member_id)
        except EnterpriseError as exc:
            return str(exc), True, {}
        if bill.premium_due <= 0:
            reply = "Your premium is paid up — nothing is due right now."
        else:
            reply = (f"Your premium of ${bill.premium_due:.2f} is due by "
                     f"{bill.due_date}.")
        reply += (f" You have met ${bill.deductible_met:.2f} of your "
                  f"${bill.deductible_total:.2f} deductible.")
        return reply, True, {}

    return Flow(name="billing", steps=[
        FlowStep("report_bill", "", _report),
    ])


def build_appointment_flow() -> Flow:
    """Flow: list the member's upcoming appointments."""
    def _report(state, user_input, client, member_id):
        appts = client.list_appointments(member_id)
        if not appts:
            return "You have no upcoming appointments scheduled.", True, {}
        lines = ["Here are your upcoming appointments:"]
        for appt in appts:
            lines.append(f"- {appt.provider} on {appt.date} at {appt.time} "
                         f"({appt.appointment_id})")
        return " ".join(lines), True, {}

    return Flow(name="appointment", steps=[
        FlowStep("report_appointments", "", _report),
    ])


FLOW_BUILDERS = {
    "claims_status": build_claims_status_flow,
    "billing": build_billing_flow,
    "appointment": build_appointment_flow,
}
