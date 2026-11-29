import pytest

from support_automation.integrations import (
    IntegrationHub, Outbox, summarize_for_handoff,
)


def test_ticket_created_syncs_zendesk_and_snowflake():
    hub = IntegrationHub()
    hub.ticket_created(7, "Login broken", "normal", "access")
    assert [e.action for e in hub.outbox.for_system("zendesk")] == ["ticket.sync"]
    assert [e.action for e in hub.outbox.for_system("snowflake")] == ["warehouse.ticket_row"]
    assert hub.outbox.for_system("slack") == []


def test_urgent_ticket_created_pages_slack():
    hub = IntegrationHub()
    hub.ticket_created(8, "Outage", "urgent", "platform")
    slack = hub.outbox.for_system("slack")
    assert len(slack) == 1
    assert slack[0].action == "message.post"
    assert slack[0].payload["channel"] == "#support-urgent"
    assert "8" in slack[0].payload["text"]


def test_ticket_solved_writes_note_and_row():
    hub = IntegrationHub()
    hub.ticket_solved(9, "Reset the password. Verified login works. Closed the ticket.")
    zendesk = hub.outbox.for_system("zendesk")
    assert [e.action for e in zendesk] == ["ticket.sync", "ticket.internal_note"]
    assert hub.outbox.for_system("snowflake")[0].payload["status"] == "solved"


def test_salesforce_and_gitlab_links_recorded():
    hub = IntegrationHub()
    hub.salesforce.link_case(3, "Acme Corp", "CASE-100")
    hub.gitlab.create_issue(3, "support-apps", "Fix routing rule for billing")
    hub.gitlab.link_issue(3, "support-apps", 42)
    assert hub.outbox.for_system("salesforce")[0].payload["case_id"] == "CASE-100"
    gitlab = hub.outbox.for_system("gitlab")
    assert [e.action for e in gitlab] == ["issue.create", "issue.link"]


def test_outbox_sequence_numbers_increase():
    outbox = Outbox()
    outbox.emit("zendesk", "a", {})
    outbox.emit("slack", "b", {})
    assert [e.seq for e in outbox.entries] == [1, 2]


def test_slack_rejects_empty_text():
    hub = IntegrationHub()
    with pytest.raises(ValueError, match="must not be empty"):
        hub.slack.notify_channel("#general", "   ")


def test_summarize_picks_first_sentences():
    text = ("The sync failed at 09:00. Agents could not load tickets. "
            "The retry fixed it. No data was lost.")
    assert summarize_for_handoff(text, max_sentences=2) == (
        "The sync failed at 09:00. Agents could not load tickets.")


def test_summarize_short_text_unchanged():
    assert summarize_for_handoff("One sentence only.") == "One sentence only."


def test_snowflake_sla_snapshot():
    hub = IntegrationHub()
    hub.snowflake.write_sla_snapshot(5, breached=True, minutes_remaining=-30)
    row = hub.outbox.for_system("snowflake")[0].payload
    assert row["breached"] is True and row["resolution_minutes_remaining"] == -30
