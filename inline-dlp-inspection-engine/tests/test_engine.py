"""End-to-end tests for the inspection engine."""

from dlp.engine import CHUNK_SIZE, Engine, InspectionRequest

CARD = "4111 1111 1111 1111"


def _req(body, direction="upload", path="/upload/x", rid="r1"):
    return InspectionRequest(request_id=rid, direction=direction,
                            method="POST", path=path, body=body)


def test_restricted_upload_blocked_end_to_end():
    engine = Engine()
    result = engine.inspect(_req(f"Expense. Credit card {CARD} on file."))
    assert result.action == "BLOCK"
    assert result.label == "restricted"
    assert result.findings_count >= 1
    assert result.audit_id


def test_confidential_download_redacts_values():
    engine = Engine()
    result = engine.inspect(_req(
        "Clinical trial notes. Patient follow-up and treatment plan.",
        direction="download", path="/files/notes"))
    assert result.action == "REDACT"
    assert result.label == "confidential"
    assert result.redacted_body is not None


def test_clean_request_allowed():
    engine = Engine()
    result = engine.inspect(_req("Launch notes: dashboard ships Monday."))
    assert result.action == "ALLOW"
    assert result.label == "public"


def test_oversize_body_fail_open_by_default():
    engine = Engine(max_body_bytes=100)
    result = engine.inspect(_req("x" * 200))
    assert result.action == "ALLOW"
    assert result.rule_name == "fail-open"


def test_oversize_body_fail_closed_blocks():
    engine = Engine(fail_mode="fail-closed", max_body_bytes=100)
    result = engine.inspect(_req("x" * 200))
    assert result.action == "BLOCK"
    assert result.rule_name == "fail-closed"


def test_metrics_and_audit_record_every_inspection():
    engine = Engine()
    engine.inspect(_req("Launch notes: dashboard ships Monday.", rid="a"))
    engine.inspect(_req(f"Credit card {CARD} on file for payment.", rid="b"))
    summary = engine.metrics.summary()
    assert summary["requests_total"] == 2
    assert summary["by_action"].get("ALLOW", 0) == 1
    assert summary["by_action"].get("BLOCK", 0) == 1
    assert len(engine.audit.for_request("a")) == 1
    assert len(engine.audit.for_request("b")) == 1


def test_chunked_scan_finds_pattern_across_boundary():
    # Card straddles the 64 KiB chunk boundary; the overlap must catch it.
    pad = "lorem ipsum dolor sit amet. " * 2400  # ~67 KiB of filler
    cut = CHUNK_SIZE - 5
    # Spaces around the card so it has word boundaries on both sides.
    body = pad[:cut] + " " + CARD + " " + pad[cut + len(CARD):]
    assert len(body) > CHUNK_SIZE
    engine = Engine()
    result = engine.inspect(_req(body))
    # The card straddles the boundary: chunk 0 only sees a partial number,
    # chunk 1 (starting 256 chars earlier) sees the whole card.
    assert result.findings_count >= 1
    assert result.label in ("internal", "confidential", "restricted")
    assert result.action in ("LOG_ONLY", "REDACT", "BLOCK")


def test_invalid_fail_mode_rejected():
    try:
        Engine(fail_mode="fail-sometimes")
    except ValueError:
        return
    raise AssertionError("invalid fail_mode was accepted")
