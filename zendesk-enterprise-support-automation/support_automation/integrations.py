"""Integrations: deterministic stand-in adapters for the enterprise systems
the platform talks to — Zendesk, Snowflake, Salesforce, Slack, GitLab, and
a Claude-shaped summariser.

These are NOT live API clients: no network calls, no credentials, no real
accounts. Each adapter records every call in a shared outbox so the
platform's behaviour (what was synced, notified, or linked, and in what
order) is fully testable offline. A real deployment swaps an adapter for
one that speaks the vendor API behind the same interface; the platform
code that calls `emit()` never changes.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class OutboxEntry:
    system: str
    action: str
    payload: dict
    seq: int


@dataclass
class Outbox:
    entries: list[OutboxEntry] = field(default_factory=list)

    def emit(self, system: str, action: str, payload: dict) -> OutboxEntry:
        entry = OutboxEntry(system, action, payload, len(self.entries) + 1)
        self.entries.append(entry)
        return entry

    def for_system(self, system: str) -> list[OutboxEntry]:
        return [e for e in self.entries if e.system == system]


class BaseAdapter:
    system = "base"

    def __init__(self, outbox: Outbox) -> None:
        self.outbox = outbox

    def emit(self, action: str, payload: dict) -> OutboxEntry:
        return self.outbox.emit(self.system, action, payload)


class ZendeskAdapter(BaseAdapter):
    system = "zendesk"

    def sync_ticket(self, ticket_id: int, status: str, assignee: str | None) -> OutboxEntry:
        return self.emit("ticket.sync", {"ticket_id": ticket_id, "status": status,
                                         "assignee": assignee})

    def add_internal_note(self, ticket_id: int, note: str) -> OutboxEntry:
        return self.emit("ticket.internal_note", {"ticket_id": ticket_id, "note": note})


class SnowflakeAdapter(BaseAdapter):
    system = "snowflake"

    def write_ticket_row(self, ticket_id: int, fields: dict) -> OutboxEntry:
        row = {"ticket_id": ticket_id, **fields}
        return self.emit("warehouse.ticket_row", row)

    def write_sla_snapshot(self, ticket_id: int, breached: bool,
                           minutes_remaining: int) -> OutboxEntry:
        return self.emit("warehouse.sla_snapshot",
                         {"ticket_id": ticket_id, "breached": breached,
                          "resolution_minutes_remaining": minutes_remaining})


class SalesforceAdapter(BaseAdapter):
    system = "salesforce"

    def link_case(self, ticket_id: int, account: str, case_id: str) -> OutboxEntry:
        return self.emit("case.link", {"ticket_id": ticket_id, "account": account,
                                       "case_id": case_id})


class SlackAdapter(BaseAdapter):
    system = "slack"

    def notify_channel(self, channel: str, text: str) -> OutboxEntry:
        if not text.strip():
            raise ValueError("Slack notification text must not be empty")
        return self.emit("message.post", {"channel": channel, "text": text})

    def notify_urgent(self, ticket_id: int, subject: str) -> OutboxEntry:
        return self.notify_channel(
            "#support-urgent", f"URGENT ticket {ticket_id}: {subject}")


class GitLabAdapter(BaseAdapter):
    system = "gitlab"

    def link_issue(self, ticket_id: int, project: str, issue_iid: int) -> OutboxEntry:
        return self.emit("issue.link", {"ticket_id": ticket_id, "project": project,
                                        "issue_iid": issue_iid})

    def create_issue(self, ticket_id: int, project: str, title: str) -> OutboxEntry:
        return self.emit("issue.create", {"ticket_id": ticket_id, "project": project,
                                          "title": title})


def summarize_for_handoff(text: str, max_sentences: int = 3) -> str:
    """Deterministic extractive stand-in for a Claude summary call.

    Picks the first sentences up to the limit, so handoff notes are
    reproducible without a model call. A model-backed summariser plugs
    into this same function signature.
    """
    sentences = [s.strip() for s in text.replace("\n", " ").split(". ") if s.strip()]
    picked = sentences[:max_sentences]
    out = ". ".join(picked)
    if out and not out.endswith("."):
        out += "."
    return out


class IntegrationHub:
    """One place that wires a ticket event to every downstream system."""

    def __init__(self, outbox: Outbox | None = None) -> None:
        self.outbox = outbox or Outbox()
        self.zendesk = ZendeskAdapter(self.outbox)
        self.snowflake = SnowflakeAdapter(self.outbox)
        self.salesforce = SalesforceAdapter(self.outbox)
        self.slack = SlackAdapter(self.outbox)
        self.gitlab = GitLabAdapter(self.outbox)

    def ticket_created(self, ticket_id: int, subject: str, priority: str,
                       product_area: str) -> None:
        self.zendesk.sync_ticket(ticket_id, "new", None)
        self.snowflake.write_ticket_row(ticket_id, {
            "subject": subject, "priority": priority,
            "product_area": product_area})
        if priority == "urgent":
            self.slack.notify_urgent(ticket_id, subject)

    def ticket_solved(self, ticket_id: int, summary: str) -> None:
        self.zendesk.sync_ticket(ticket_id, "solved", None)
        self.zendesk.add_internal_note(ticket_id, summarize_for_handoff(summary))
        self.snowflake.write_ticket_row(ticket_id, {"status": "solved"})
