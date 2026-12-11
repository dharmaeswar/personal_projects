import pytest
from bizhub.enterprise_apps import EnterpriseAppService, AppError

@pytest.fixture()
def svc():
    return EnterpriseAppService()

def make(svc, **kw):
    d = dict(module="procurement", record_type="purchase_order",
             title="Laptops", amount_cents=500000, requester="amy")
    d.update(kw); return svc.create_record(**d)

def test_create_defaults_draft_and_audits(svc):
    r = make(svc); assert r["status"] == "DRAFT"
    trail = svc.audit_trail(r["id"])
    assert len(trail) == 1 and trail[0]["action"] == "create"

def test_unknown_module_rejected(svc):
    with pytest.raises(AppError) as e: make(svc, module="sales")
    assert e.value.status == 422

def test_negative_amount_rejected(svc):
    with pytest.raises(AppError): make(svc, amount_cents=-1)

def test_missing_fields_rejected(svc):
    with pytest.raises(AppError): make(svc, title="")

def test_idempotent_create_replays_original(svc):
    a = make(svc, idempotency_key="k1"); b = make(svc, idempotency_key="k1")
    assert a["id"] == b["id"] and len(svc.search()) == 1

def test_happy_path_workflow(svc):
    r = make(svc)
    svc.transition(r["id"], "SUBMITTED", "amy")
    svc.transition(r["id"], "APPROVED", "boss")
    out = svc.transition(r["id"], "POSTED", "system")
    assert out["status"] == "POSTED"
    assert [a["to_status"] for a in svc.audit_trail(r["id"])] == \
        ["DRAFT", "SUBMITTED", "APPROVED", "POSTED"]

def test_illegal_transition_rejected(svc):
    r = make(svc)
    with pytest.raises(AppError) as e:
        svc.transition(r["id"], "POSTED", "amy")
    assert e.value.status == 409

def test_segregation_of_duties(svc):
    r = make(svc); svc.transition(r["id"], "SUBMITTED", "amy")
    with pytest.raises(AppError) as e:
        svc.transition(r["id"], "APPROVED", "amy")
    assert e.value.status == 403

def test_rejected_can_return_to_draft(svc):
    r = make(svc); svc.transition(r["id"], "SUBMITTED", "amy")
    svc.transition(r["id"], "REJECTED", "boss")
    assert svc.transition(r["id"], "DRAFT", "amy")["status"] == "DRAFT"

def test_search_filters(svc):
    make(svc); make(svc, module="finance", record_type="journal",
                    amount_cents=100)
    assert len(svc.search(module="finance")) == 1
    assert len(svc.search(min_amount_cents=1000)) == 1
    assert len(svc.search(status="DRAFT")) == 2

def test_module_summary_sql_aggregate(svc):
    make(svc); make(svc, title="Monitors", amount_cents=100000)
    s = svc.module_summary()
    assert s[0]["module"] == "procurement" and s[0]["n"] == 2
    assert s[0]["total"] == 600000

def test_missing_record_404(svc):
    with pytest.raises(AppError) as e: svc.get_record(999)
    assert e.value.status == 404

def test_rest_dispatch(svc):
    status, rec = svc.handle("POST", "/records", {
        "module": "hr", "record_type": "requisition", "title": "Analyst",
        "amount_cents": 0, "requester": "amy"})
    assert status == 201
    status, out = svc.handle("POST", f"/records/{rec['id']}/transition",
                             {"to_status": "SUBMITTED", "actor": "amy"})
    assert status == 200 and out["status"] == "SUBMITTED"
    status, out = svc.handle("GET", "/summary")
    assert status == 200 and out["summary"][0]["module"] == "hr"
    assert svc.handle("GET", "/nope")[0] == 404
    assert svc.handle("POST", "/records", {"module": "x"})[0] == 422
