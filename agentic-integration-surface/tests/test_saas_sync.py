import pytest

from integration_surface.saas_sync import (
    SaasSyncEngine, sign_payload, to_cdm, verify_signature,
)

CRM = {"Id": "C1", "Name": "Ada", "Email": "ada@example.com",
       "AccountId": "A9", "UpdatedAt": "2026-12-12T00:00:00Z"}
ERP = {"party_id": "E1", "party_name": "Grace",
       "contact_email": "g@example.com", "org_id": "O1",
       "last_modified": "2026-12-12T00:00:00Z"}


def test_cdm_maps_both_sources_to_same_shape():
    a, b = to_cdm("crm", CRM), to_cdm("erp", ERP)
    assert set(a) == set(b)
    assert a["external_id"] == "C1" and b["email"] == "g@example.com"


def test_cdm_rejects_missing_required_and_unknown_source():
    with pytest.raises(ValueError):
        to_cdm("crm", {"Id": "C2", "Name": "No Email"})
    with pytest.raises(ValueError):
        to_cdm("unknown", CRM)


def test_hmac_signature_roundtrip_and_tamper():
    sig = sign_payload("s", {"a": 1})
    assert verify_signature("s", {"a": 1}, sig)
    assert not verify_signature("s", {"a": 2}, sig)
    assert not verify_signature("other", {"a": 1}, sig)


def test_publish_delivers_to_target():
    eng = SaasSyncEngine()
    out = eng.publish_event("crm", CRM, "k1")
    assert out["status"] == "delivered" and eng.target["C1"]["display_name"] == "Ada"


def test_idempotency_key_deduplicates():
    eng = SaasSyncEngine()
    eng.publish_event("crm", CRM, "k1")
    out = eng.publish_event("crm", CRM, "k1")
    assert out["status"] == "deduplicated" and eng.metrics.deduplicated == 1


def test_retry_with_exponential_backoff_then_success():
    eng = SaasSyncEngine(fail_first=2, max_retries=3)
    out = eng.publish_event("erp", ERP, "k2")
    assert out["status"] == "delivered" and out["attempts"] == 3
    assert out["backoff_s"] == [1, 2] and eng.metrics.retried == 2


def test_exhausted_retries_dead_letter():
    eng = SaasSyncEngine(fail_first=99, max_retries=2)
    out = eng.publish_event("crm", CRM, "k3")
    assert out["status"] == "dead_lettered" and len(eng.dead_letter) == 1
    assert "C1" not in eng.target


def test_invalid_record_rejected_not_delivered():
    eng = SaasSyncEngine()
    out = eng.publish_event("crm", {"Id": "X"}, "k4")
    assert out["status"] == "rejected" and eng.metrics.rejected == 1


def test_batch_partial_success_counts():
    eng = SaasSyncEngine()
    out = eng.sync_batch("crm", [CRM, {"Id": "bad"},
                                 dict(CRM, Id="C7", Email="c7@example.com")])
    assert out["total"] == 3
    assert out["counts"] == {"delivered": 2, "rejected": 1}


def test_prometheus_metrics_render():
    eng = SaasSyncEngine()
    eng.publish_event("crm", CRM, "k1")
    text = eng.metrics.render_prometheus()
    assert "saas_sync_delivered_total 1" in text
    assert "# TYPE saas_sync_retried_total counter" in text
