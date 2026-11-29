import pytest

from support_automation.forms import (
    access_request_form, decide_approval, incident_form, submit_form,
)
from support_automation.tickets import TicketStore


def test_access_form_rejects_missing_justification():
    form = access_request_form()
    problems = form.validate({
        "subject": "Need Snowflake access", "system": "snowflake",
        "manager_email": "mgr@example.com"})
    assert "missing required field: justification" in problems


def test_access_form_rejects_bad_system_choice():
    form = access_request_form()
    problems = form.validate({
        "subject": "x", "system": "mainframe", "justification": "y",
        "manager_email": "mgr@example.com"})
    assert any("must be one of" in p for p in problems)


def test_access_form_rejects_bad_manager_email():
    form = access_request_form()
    problems = form.validate({
        "subject": "x", "system": "zendesk", "justification": "y",
        "manager_email": "not-an-email"})
    assert any("email" in p for p in problems)


def test_access_form_valid_submission_opens_approval():
    store = TicketStore()
    ticket, approval = submit_form(
        access_request_form(),
        {"subject": "Need Snowflake access", "system": "snowflake",
         "justification": "quarterly reporting", "manager_email": "mgr@example.com",
         "priority": "high"},
        store, "newhire@example.com")
    assert ticket.product_area == "access"
    assert ticket.priority.value == "high"
    assert "awaiting-approval" in ticket.tags
    assert approval is not None
    assert approval.ticket_id == ticket.id
    assert approval.approved is None


def test_incident_form_needs_no_approval():
    store = TicketStore()
    ticket, approval = submit_form(
        incident_form(),
        {"subject": "Zendesk sync down", "impact": "all agents",
         "priority": "urgent", "started_at": "2026-11-29 09:00"},
        store, "oncall@example.com")
    assert approval is None
    assert ticket.priority.value == "urgent"


def test_submit_form_raises_on_invalid_answers():
    store = TicketStore()
    with pytest.raises(ValueError, match="missing required field"):
        submit_form(incident_form(), {"subject": "x"}, store, "a@example.com")


def test_decide_approval_once_only():
    store = TicketStore()
    _, approval = submit_form(
        access_request_form(),
        {"subject": "Need access", "system": "gitlab",
         "justification": "onboarding", "manager_email": "mgr@example.com"},
        store, "newhire@example.com")
    decide_approval(approval, True, "mgr@example.com", "approved for 90 days")
    assert approval.approved is True
    assert approval.decided_by == "mgr@example.com"
    with pytest.raises(ValueError, match="already decided"):
        decide_approval(approval, False, "mgr@example.com")


def test_number_field_validation():
    form = incident_form()
    form.fields.append(__import__("support_automation.forms", fromlist=["FormField"]).FormField(
        "affected_users", "Affected users", field_type="number"))
    problems = form.validate({
        "subject": "x", "impact": "y", "priority": "low",
        "started_at": "now", "affected_users": "many"})
    assert any("must be a number" in p for p in problems)
