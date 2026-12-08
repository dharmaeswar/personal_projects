"""Tests for structured logging / trace correlation."""

import json

from rcm_billing.observability import current_trace_id, log_event, new_trace_id


def test_log_event_is_json_with_trace_id(capsys):
    trace = new_trace_id()
    log_event("claim.submitted", claim_id="CLM-1")
    out = capsys.readouterr().out.strip()
    record = json.loads(out)
    assert record["event"] == "claim.submitted"
    assert record["claim_id"] == "CLM-1"
    assert record["trace_id"] == trace


def test_new_trace_id_changes_per_request():
    first = new_trace_id()
    second = new_trace_id()
    assert first != second
    assert current_trace_id() == second
