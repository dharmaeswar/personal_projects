from qe_triage.classifier import (
    ASSERTION,
    CONFIG,
    DEPENDENCY,
    FLAKY,
    INFRA,
    TIMEOUT,
    UNKNOWN,
    classify_failure,
    classify_run,
)


def _fail(test, error):
    return {"test": test, "suite": "s", "status": "fail", "error": error}


def test_config_missing_env_var():
    assert classify_failure(_fail("t1", "Missing environment variable SEARCH_API_KEY")) == CONFIG


def test_dependency_missing_module():
    assert classify_failure(_fail("t1", "ModuleNotFoundError: No module named 'pdfkit'")) == DEPENDENCY


def test_infra_connection_pool():
    assert classify_failure(_fail("t1", "Connection pool timeout: no connection available after 30s")) == INFRA


def test_timeout_keyword():
    assert classify_failure(_fail("t1", "Timeout waiting for sandbox gateway response")) == TIMEOUT


def test_assertion_mismatch():
    assert classify_failure(_fail("t1", "AssertionError: expected 2026-12-09 got 2026-12-08")) == ASSERTION


def test_unknown_when_no_rule_matches():
    assert classify_failure(_fail("t1", "Segmentation fault (core dumped)")) == UNKNOWN


def test_passing_result_classifies_none():
    assert classify_failure({"test": "t1", "status": "pass"}) is None


def test_flaky_history_beats_keyword_match():
    history = [
        {"test": "t1", "status": "pass"},
        {"test": "t1", "status": "fail"},
    ]
    # Timeout keyword would say TIMEOUT; mixed history says FLAKY.
    assert classify_failure(_fail("t1", "Timeout waiting for gateway"), history) == FLAKY


def test_consistent_failure_history_does_not_trigger_flaky():
    history = [{"test": "t1", "status": "fail"}, {"test": "t1", "status": "fail"}]
    assert classify_failure(_fail("t1", "Timeout waiting for gateway"), history) == TIMEOUT


def test_classify_run_only_covers_failures():
    results = [
        _fail("t1", "Timeout waiting for gateway"),
        {"test": "t2", "status": "pass"},
        _fail("t3", "Missing environment variable X"),
    ]
    assert classify_run(results) == {"t1": TIMEOUT, "t3": CONFIG}
