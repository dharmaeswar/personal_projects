"""Request forms and approval chains.

A form is a versioned set of fields. Submissions are validated before a
ticket exists, so a bad request never becomes a bad ticket. Requests that
grant access or spend money need an approver; the ticket is created in
`pending` approval and only becomes actionable once approved.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .tickets import Channel, Priority, Ticket, TicketStore


@dataclass
class FormField:
    name: str
    label: str
    required: bool = False
    field_type: str = "text"  # text | email | choice | number
    choices: list[str] = field(default_factory=list)


@dataclass
class RequestForm:
    key: str
    title: str
    version: int
    fields: list[FormField]
    product_area: str
    needs_approval: bool = False
    approver_group: str | None = None

    def validate(self, answers: dict) -> list[str]:
        problems: list[str] = []
        for f in self.fields:
            value = answers.get(f.name)
            if f.required and (value is None or str(value).strip() == ""):
                problems.append(f"missing required field: {f.name}")
                continue
            if value is None:
                continue
            if f.field_type == "email" and "@" not in str(value):
                problems.append(f"{f.name} is not a valid email address")
            if f.field_type == "choice" and f.choices and str(value) not in f.choices:
                problems.append(f"{f.name} must be one of {', '.join(f.choices)}")
            if f.field_type == "number":
                try:
                    float(value)
                except (TypeError, ValueError):
                    problems.append(f"{f.name} must be a number")
        return problems


@dataclass
class Approval:
    ticket_id: int
    approver_group: str
    approved: bool | None = None  # None = pending
    decided_by: str | None = None
    note: str = ""


def submit_form(form: RequestForm, answers: dict, store: TicketStore,
                requester_email: str) -> tuple[Ticket, Approval | None]:
    """Validate, create the ticket, and open an approval when required."""
    problems = form.validate(answers)
    if problems:
        raise ValueError("; ".join(problems))
    subject = str(answers.get("subject", form.title))
    priority = Priority(str(answers.get("priority", "normal")))
    ticket = store.create({
        "subject": subject,
        "requester_email": requester_email,
        "product_area": form.product_area,
        "priority": priority.value,
        "channel": Channel.WEB.value,
        "custom_fields": {k: str(v) for k, v in answers.items()
                          if k not in ("subject", "priority")},
    })
    ticket.add_tag(f"form:{form.key}:v{form.version}")
    approval = None
    if form.needs_approval:
        approval = Approval(ticket_id=ticket.id,
                            approver_group=form.approver_group or "managers")
        ticket.add_tag("awaiting-approval")
    return ticket, approval


def decide_approval(approval: Approval, approved: bool, decided_by: str,
                    note: str = "") -> None:
    if approval.approved is not None:
        raise ValueError(f"approval for ticket {approval.ticket_id} already decided")
    approval.approved = approved
    approval.decided_by = decided_by
    approval.note = note


def access_request_form() -> RequestForm:
    return RequestForm(
        key="access-request", title="Access Request", version=2,
        product_area="access", needs_approval=True, approver_group="managers",
        fields=[
            FormField("subject", "What access do you need?", required=True),
            FormField("system", "System", required=True, field_type="choice",
                      choices=["zendesk", "salesforce", "snowflake", "gitlab", "slack"]),
            FormField("justification", "Business justification", required=True),
            FormField("manager_email", "Manager email", required=True,
                      field_type="email"),
            FormField("priority", "Priority", field_type="choice",
                      choices=["low", "normal", "high", "urgent"]),
        ],
    )


def incident_form() -> RequestForm:
    return RequestForm(
        key="incident", title="Report an Incident", version=1,
        product_area="platform", needs_approval=False,
        fields=[
            FormField("subject", "What broke?", required=True),
            FormField("impact", "Who is affected?", required=True),
            FormField("priority", "Priority", required=True, field_type="choice",
                      choices=["low", "normal", "high", "urgent"]),
            FormField("started_at", "When did it start?", required=True),
        ],
    )
