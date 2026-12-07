"""Tests for the Replication Service module (SAP Business Data Cloud
pattern): PII masking, access control, audit logging, cost metering,
partition advice, Spark Connect job specs, and batch/streaming runs."""

from spark_pipeline import replication as rep


def _grants():
    return {
        "data-engineer": {"lake.orders_ai_ready", "lake.customers_ai_ready"},
        "analyst": {"lake.orders_ai_ready"},
        "auditor": set(),
    }


POLICY = {"customer_email": "mask", "customer_phone": "hash"}


# --- masking ---

def test_mask_email_keeps_domain():
    assert rep.mask_value("alice@example.com", "mask") == "***@example.com"


def test_mask_phone_keeps_last_four():
    out = rep.mask_value("+1-716-555-1234", "mask")
    assert out.endswith("1234") and out.startswith("***")


def test_hash_is_stable_and_short():
    a = rep.mask_value("alice@example.com", "hash")
    b = rep.mask_value("alice@example.com", "hash")
    assert a == b and len(a) == 16


def test_redact_returns_none():
    assert rep.mask_value("alice@example.com", "redact") is None


def test_mask_empty_returns_none():
    assert rep.mask_value("", "mask") is None


def test_mask_unknown_method_raises():
    try:
        rep.mask_value("x", "scramble")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_apply_masking_leaves_unlisted_columns():
    row = {"customer_email": "a@b.com", "order_amount": 10.0}
    out = rep.apply_masking(row, POLICY)
    assert out["customer_email"] == "***@b.com"
    assert out["order_amount"] == 10.0
    assert row["customer_email"] == "a@b.com"  # input untouched


# --- access control ---

def test_access_allowed_for_granted_role():
    allowed, _ = rep.check_access("analyst", "lake.orders_ai_ready", _grants())
    assert allowed is True


def test_access_denied_without_grant():
    allowed, reason = rep.check_access("auditor", "lake.orders_ai_ready", _grants())
    assert allowed is False and "auditor" in reason


# --- audit log ---

def test_audit_entries_are_sequential():
    log = []
    rep.audit_event(log, "start", "de", "x")
    rep.audit_event(log, "end", "de", "y")
    assert [e["seq"] for e in log] == [1, 2]
    assert log[0]["action"] == "start" and log[1]["action"] == "end"


# --- cost metering ---

def test_cost_lines_add_up():
    cost = rep.estimate_cost(100, 1024 ** 3, 10, 2.0)
    assert cost["compute_usd"] == 1.2
    assert cost["storage_usd"] == 0.023
    assert cost["egress_usd"] == 0.18
    assert cost["total_usd"] == round(1.2 + 0.023 + 0.18, 4)


def test_cost_zero_rows_is_zero():
    cost = rep.estimate_cost(0, 0, 0, 0.0)
    assert cost["total_usd"] == 0.0


# --- partition advice ---

def test_small_table_single_partition_and_cache():
    plan = rep.partition_plan(10 * 1024 * 1024)
    assert plan["partitions"] == 1
    assert plan["cache_recommended"] is True


def test_large_table_many_partitions_no_cache():
    plan = rep.partition_plan(3 * 1024 ** 3)
    assert plan["partitions"] == 24
    assert plan["cache_recommended"] is False


# --- Spark Connect job spec ---

def test_job_spec_validates():
    spec = rep.spark_connect_job("orders-replication", "replication.run",
                                 mode="streaming")
    assert spec["status"] == "validated-not-submitted"
    assert spec["spark_connect"] is True


def test_job_spec_bad_mode_raises():
    try:
        rep.spark_connect_job("j", "m", mode="oneshot")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


# --- replication runs ---

def test_batch_run_lands_44_quarantines_4():
    rows = rep.seed_source_rows()
    landed, quarantined, log, cost = rep.replicate_batch(
        rows, POLICY, _grants(), "data-engineer")
    assert len(landed) == 44
    assert len(quarantined) == 4
    assert all("@" in r["customer_email"] and r["customer_email"].startswith("***")
               for r in landed)
    assert cost["rows"] == 44
    assert log[0]["action"] == "replication_started"
    assert log[-1]["action"] == "replication_finished"


def test_batch_run_denied_role_lands_nothing():
    rows = rep.seed_source_rows()
    landed, quarantined, log, cost = rep.replicate_batch(
        rows, POLICY, _grants(), "auditor")
    assert landed == [] and len(quarantined) == 48
    assert log[0]["action"] == "access_denied"


def test_stream_run_rolls_up_micro_batches():
    rows = rep.seed_source_rows()
    batches = [rows[:24], rows[24:]]
    summary = rep.replicate_stream(batches, POLICY, _grants(), "data-engineer")
    assert len(summary["landed"]) == 44
    assert len(summary["quarantined"]) == 4
    assert summary["micro_batches"] == 2
    assert summary["total_cost"]["total_usd"] > 0
