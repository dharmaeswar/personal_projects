from enterprise_data_services.wealth_integration import (
    WealthDataAPI, advisor_data_product, integrate, llm_summary, validate_record)

RECS = [
    {"account_id": "A1", "advisor_id": "ADV1", "product": "annuity",
     "balance": 100.0, "as_of": "2026-12-01", "ingest_seq": 1},
    {"account_id": "A1", "advisor_id": "ADV1", "product": "annuity",
     "balance": 120.0, "as_of": "2026-12-02", "ingest_seq": 2},
    {"account_id": "A2", "advisor_id": "ADV1", "product": "brokerage",
     "balance": 50.0, "as_of": "2026-12-02", "ingest_seq": 1},
    {"account_id": "A3", "advisor_id": "ADV2", "product": "crypto",
     "balance": 10.0, "as_of": "2026-12-02", "ingest_seq": 1},
    {"account_id": "A4", "advisor_id": "ADV2", "product": "retirement",
     "balance": -5.0, "as_of": "2026-12-02", "ingest_seq": 1},
    {"advisor_id": "ADV2", "product": "insurance", "balance": 10.0,
     "as_of": "2026-12-02", "ingest_seq": 1},
]


def test_validate_ok():
    assert validate_record(RECS[0]) == []


def test_validate_unknown_product_and_bad_balance():
    assert "unknown_product" in validate_record(RECS[3])
    assert "bad_balance" in validate_record(RECS[4])


def test_validate_missing_field():
    assert "missing:account_id" in validate_record(RECS[5])


def test_integrate_quarantines_bad_rows():
    out = integrate(RECS)
    assert len(out["quarantined"]) == 3
    assert out["input_count"] == 6


def test_integrate_dedupes_latest_ingest_wins():
    out = integrate(RECS)
    a1 = [a for a in out["accounts"] if a["account_id"] == "A1"][0]
    assert a1["balance"] == 120.0 and len(out["accounts"]) == 2


def test_advisor_data_product_aggregates():
    prod = advisor_data_product(integrate(RECS)["accounts"])
    assert prod["ADV1"]["accounts"] == 2
    assert prod["ADV1"]["total_balance"] == 170.0
    assert prod["ADV1"]["by_product"] == {"annuity": 120.0, "brokerage": 50.0}


def _api():
    return WealthDataAPI(integrate(RECS)["accounts"])


def test_api_summary_ok_with_version_and_etag():
    r = _api().get_advisor_summary("svc", {"read:advisor_summary"}, "ADV1")
    assert r["status"] == 200 and r["data"]["version"] == "v1" and r["data"]["etag"]


def test_api_forbidden_without_scope():
    r = _api().get_advisor_summary("svc", set(), "ADV1")
    assert r["status"] == 403 and r["needed"] == "read:advisor_summary"


def test_api_advisor_not_found():
    r = _api().get_advisor_summary("svc", {"read:advisor_summary"}, "NOPE")
    assert r["status"] == 404


def test_api_account_returns_governed_fields_only():
    r = _api().get_account("svc", {"read:account"}, "A1")
    assert r["status"] == 200 and "ingest_seq" not in r["data"]


def test_api_account_not_found():
    assert _api().get_account("svc", {"read:account"}, "ZZ")["status"] == 404


def test_api_audit_logs_every_call():
    api = _api()
    api.get_account("svc", {"read:account"}, "A1")
    api.get_account("svc", set(), "A1")
    assert [e["outcome"] for e in api.audit.entries] == ["ok", "forbidden"]
    assert all(e["latency_ms"] >= 0 for e in api.audit.entries)


def test_llm_summary_cites_records():
    out = llm_summary(integrate(RECS)["accounts"], "ADV1")
    assert not out["refused"] and out["citations"] == ["A1", "A2"]
    assert "170.00" in out["answer"]


def test_llm_summary_refuses_without_evidence():
    out = llm_summary(integrate(RECS)["accounts"], "GHOST")
    assert out["refused"] and out["answer"] is None
