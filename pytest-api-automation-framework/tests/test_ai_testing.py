"""Tests for ai_testing: self-healing locators, anomaly detection,
automated test generation. The generated-code test writes the output
to a temp file, imports it, and runs the generated tests against the
live sample API booted by conftest.py.
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import pytest

from ai_testing import anomaly, generator
from ai_testing.self_healing import (
    HealingLog,
    Locator,
    StubDriver,
    find_with_timeout,
)


# --- self-healing locators ---

def test_primary_locator_resolves_without_healing():
    driver = StubDriver({("id", "submit-btn"): "button-el"})
    locator = Locator("submit", [("id", "submit-btn"),
                                 ("css", "button[type=submit]")])
    element, healing = locator.resolve(driver)
    assert element == "button-el"
    assert healing is None


def test_fallback_heals_when_primary_breaks_and_logs_it():
    driver = StubDriver({("id", "submit-btn"): "button-el",
                         ("css", "button[type=submit]"): "button-el"})
    driver.break_("id", "submit-btn")
    locator = Locator("submit", [("id", "submit-btn"),
                                 ("css", "button[type=submit]"),
                                 ("text", "Submit")])
    log = HealingLog()
    element, healing = locator.resolve(driver, log=log.events)
    assert element == "button-el"
    assert healing["used"] == "css=button[type=submit]"
    assert healing["missed"] == ["id=submit-btn"]
    assert "1 locator(s) healed" in log.report()


def test_all_strategies_failing_raises_lookup_error():
    driver = StubDriver({})
    locator = Locator("gone", [("id", "gone"), ("css", ".gone")])
    with pytest.raises(LookupError, match="failed all strategies"):
        locator.resolve(driver)


def test_find_with_timeout_waits_for_late_element():
    driver = StubDriver({})
    locator = Locator("late", [("id", "late-btn")])

    def add_late():
        import threading
        import time as _time
        _time.sleep(0.2)
        driver.add("id", "late-btn", "late-el")

    import threading
    threading.Thread(target=add_late, daemon=True).start()
    element, _ = find_with_timeout(locator, driver, timeout=2.0, poll=0.05)
    assert element == "late-el"


def test_empty_strategy_list_rejected():
    with pytest.raises(ValueError):
        Locator("bad", [])


# --- anomaly detection ---

def _runs(test, outcomes, durations):
    return [{"test": test, "passed": p, "duration": d,
             "run": f"2026-11-{10 + i:02d}T09:00:00"}
            for i, (p, d) in enumerate(zip(outcomes, durations))]


def test_flaky_test_flagged_and_stable_test_not():
    records = _runs("a::t1", [True, False, True, True], [0.1] * 4)
    records += _runs("a::t2", [True, True, True, True], [0.1] * 4)
    result = anomaly.analyze(records)
    assert [f["test"] for f in result["flaky"]] == ["a::t1"]
    assert result["flaky"][0]["failure_rate"] == 0.25


def test_duration_drift_flagged():
    records = _runs("a::slow", [True] * 6, [0.1, 0.1, 0.1, 0.2, 0.2, 0.2])
    result = anomaly.analyze(records)
    assert len(result["slow_drift"]) == 1
    assert result["slow_drift"][0]["factor"] == 2.0


def test_recent_failures_predict_next_failure():
    records = _runs("a::dying", [True, True, False, False, False],
                    [0.1] * 5)
    result = anomaly.analyze(records)
    assert [p["test"] for p in result["predicted_failures"]] == ["a::dying"]


def test_short_history_skipped():
    records = _runs("a::new", [False, True], [0.1, 0.1])
    result = anomaly.analyze(records)
    assert result == {"flaky": [], "slow_drift": [],
                      "predicted_failures": []}


def test_report_lists_each_section():
    result = anomaly.analyze(_runs("a::t1", [True, False, True],
                                   [0.1, 0.1, 0.1]))
    text = anomaly.report(result)
    assert "flaky tests: 1" in text
    assert "a::t1" in text


# --- automated test generation ---

def test_generated_source_covers_status_keys_and_contract():
    spec = {
        "base": "http://127.0.0.1:8765",
        "endpoints": [
            {"name": "list_trades", "method": "GET",
             "path": "/trades?limit=2", "expect_status": 200,
             "expect_keys": ["items"],
             "contract": {"type": "object", "required": ["items"]}},
            {"name": "missing_trade", "method": "GET",
             "path": "/trades/999999", "expect_status": 404},
        ],
    }
    source = generator.generate_tests(spec)
    assert "def test_generated_list_trades():" in source
    assert "def test_generated_missing_trade():" in source
    assert 'assert status == 200' in source
    assert 'assert status == 404' in source
    assert 'assert "items" in payload' in source
    assert "validate(payload, contract)" in source


def test_generated_tests_run_against_live_sample_api(tmp_path):
    spec = generator.spec_from_endpoints("http://127.0.0.1:8765", [
        {"name": "health", "method": "GET", "path": "/health",
         "expect_status": 200, "expect_keys": ["status"]},
        {"name": "trades_page", "method": "GET",
         "path": "/trades?limit=2&offset=0", "expect_status": 200,
         "expect_keys": ["trades"],
         "contract": {"type": "object", "required": ["trades", "total"]}},
    ])
    source = generator.generate_tests(spec)
    module_path = tmp_path / "test_generated_api.py"
    module_path.write_text(source)
    spec_obj = importlib.util.spec_from_file_location(
        "test_generated_api", module_path)
    module = importlib.util.module_from_spec(spec_obj)
    sys.modules["test_generated_api"] = module
    spec_obj.loader.exec_module(module)
    module.test_generated_health()
    module.test_generated_trades_page()


def test_empty_spec_rejected():
    with pytest.raises(ValueError, match="no endpoints"):
        generator.generate_tests({"base": "http://x", "endpoints": []})
