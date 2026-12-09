from qe_triage.cicd import EXIT_CODES, gate_run, render_text, write_reports
from qe_triage.corpus import RUN_HISTORY, flatten_history


def test_gate_passes_when_nothing_fails():
    report = gate_run([{"test": "t1", "status": "pass"}, {"test": "t2", "status": "pass"}])
    assert report["verdict"] == "pass"
    assert report["exit_code"] == 0
    assert report["failed"] == 0


def test_gate_blocks_on_assertion_failure():
    report = gate_run(
        [{"test": "t1", "status": "fail", "error": "AssertionError: expected 1 got 2"}]
    )
    assert report["verdict"] == "block"
    assert report["exit_code"] == 2
    assert report["by_category"] == {"assertion": 1}


def test_gate_blocks_on_config_failure():
    report = gate_run(
        [{"test": "t1", "status": "fail", "error": "Missing environment variable X"}]
    )
    assert report["verdict"] == "block"


def test_gate_needs_review_for_flaky_only():
    history = flatten_history()
    report = gate_run(
        [
            {
                "test": "test_payment_retry_sandbox",
                "suite": "payments",
                "status": "fail",
                "error": "Timeout waiting for sandbox gateway response",
            }
        ],
        history,
    )
    assert report["verdict"] == "needs_review"
    assert report["exit_code"] == 1
    assert report["by_category"] == {"flaky": 1}


def test_gate_on_seeded_latest_run_blocks_and_names_flaky_tests():
    history = flatten_history()
    report = gate_run(RUN_HISTORY["run-106"], history)
    assert report["verdict"] == "block"
    assert report["total"] == 5
    assert report["failed"] == 4
    # checkout NPE is consistent (never passes) and matches no rule: unknown.
    assert report["by_category"]["unknown"] == 1
    assert report["by_category"]["config"] == 1  # missing SEARCH_API_KEY
    assert report["by_category"]["flaky"] == 2  # payment retry + pool
    flaky_names = {row["test"] for row in report["flaky_tests"]}
    assert "test_payment_retry_sandbox" in flaky_names
    assert "test_parallel_suite_pool" in flaky_names
    assert "test_checkout_price_empty_cache" not in flaky_names


def test_exit_codes_are_0_1_2():
    assert EXIT_CODES == {"pass": 0, "needs_review": 1, "block": 2}


def test_render_text_names_verdict_and_flaky_tests():
    history = flatten_history()
    report = gate_run(RUN_HISTORY["run-106"], history)
    text = render_text(report)
    assert "verdict: BLOCK" in text
    assert "test_payment_retry_sandbox" in text
    assert "Flaky tests" in text


def test_write_reports_writes_json_and_text(tmp_path):
    history = flatten_history()
    report = gate_run(RUN_HISTORY["run-106"], history)
    json_path = str(tmp_path / "report.json")
    text_path = str(tmp_path / "report.txt")
    write_reports(report, json_path, text_path)
    import json

    with open(json_path) as fh:
        saved = json.load(fh)
    assert saved["verdict"] == "block"
    with open(text_path) as fh:
        assert "verdict: BLOCK" in fh.read()
