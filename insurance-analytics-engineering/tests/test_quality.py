"""Data tests: planted defects fail exactly where they were planted."""

from src import quality


def _results(conn, schema):
    return {(r["model"], r["column"], r["test"]): r
            for r in quality.run_tests(conn, schema)}


def test_total_test_count(conn, schema):
    results = quality.run_tests(conn, schema)
    assert len(results) == 32  # 30 generic + 2 singular


def test_planted_premium_failures(conn, schema):
    r = _results(conn, schema)
    assert r[("stg_premiums", "policy_id", "not_null")]["failures"] == 3
    assert r[("stg_premiums", "amount", "non_negative")]["failures"] == 2
    assert r[("stg_premiums", "policy_id", "relationships")]["failures"] == 0


def test_planted_claim_failures(conn, schema):
    r = _results(conn, schema)
    assert r[("stg_claims", "policy_id", "relationships")]["failures"] == 2
    assert r[("stg_claims", "filed_date", "claim_before_issue")]["failures"] == 1


def test_premium_after_lapse(conn, schema):
    r = _results(conn, schema)
    assert r[("stg_premiums", "due_date", "premium_after_lapse")]["failures"] == 1


def test_dedupe_and_value_tests_pass(conn, schema):
    r = _results(conn, schema)
    assert r[("stg_policies", "policy_id", "unique")]["status"] == "PASS"
    assert r[("stg_premiums", "premium_id", "unique")]["status"] == "PASS"
    assert r[("stg_claims", "claim_id", "unique")]["status"] == "PASS"
    assert r[("mart_persistency", "persistency_rate", "range_0_1")]["status"] == "PASS"
    assert r[("mart_claims_experience", "claims_ratio", "range_0_1")]["status"] == "PASS"


def test_exactly_five_failures(conn, schema):
    failed = [t for t in quality.run_tests(conn, schema)
              if t["status"] == "FAIL"]
    assert len(failed) == 5  # 3 null policy + 2 negative amounts +
    # 2 unknown-claim policies + 1 after-lapse premium + 1 early claim
    names = {(t["model"], t["test"]) for t in failed}
    assert ("stg_premiums", "premium_after_lapse") in names
    assert ("stg_claims", "claim_before_issue") in names
