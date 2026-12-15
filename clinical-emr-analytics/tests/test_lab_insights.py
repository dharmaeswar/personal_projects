from emr_analytics.lab_insights import (abnormal_rate, clean_lab_rows,
                                        dashboard_summary, fit_abnormal_score,
                                        run_lab_insights, two_proportion_ztest)

ROWS = ([{"test": "A1C", "value": 4.8 + i * 0.04, "site": "east", "age": 40 + i}
         for i in range(20)] +
        [{"test": "A1C", "value": 7.5, "site": "west", "age": 65}] * 10 +
        [{"test": "LDL", "value": 80, "site": "west", "age": 50}] * 10)


def test_clean_flags_abnormal():
    clean, bad = clean_lab_rows(ROWS)
    assert not bad and any(r["abnormal"] for r in clean)


def test_clean_quarantines_bad_rows():
    clean, bad = clean_lab_rows([{"test": "XYZ", "value": "n/a"}])
    assert not clean and set(bad[0]["reasons"]) >= {"unknown_test", "missing_site"}


def test_negative_value_quarantined():
    _, bad = clean_lab_rows([{"test": "HGB", "value": -1, "site": "east"}])
    assert "negative_value" in bad[0]["reasons"]


def test_abnormal_rate_bounds():
    clean, _ = clean_lab_rows(ROWS)
    assert 0.0 <= abnormal_rate(clean) <= 1.0
    assert abnormal_rate([]) == 0.0


def test_ztest_detects_difference():
    clean, _ = clean_lab_rows(ROWS)
    east = [r for r in clean if r["site"] == "east"]
    west = [r for r in clean if r["site"] == "west"]
    result = two_proportion_ztest(east, west)
    assert result["rate_b"] > result["rate_a"]


def test_ztest_empty_groups():
    assert two_proportion_ztest([], [])["p_value"] == 1.0


def test_model_learns_signal():
    clean, _ = clean_lab_rows(ROWS)
    model = fit_abnormal_score(clean)
    assert model["accuracy"] >= 0.8


def test_model_empty():
    assert fit_abnormal_score([])["accuracy"] == 0.0


def test_dashboard_shape():
    clean, _ = clean_lab_rows(ROWS)
    summary = dashboard_summary(clean)
    assert summary["total"] == len(clean)
    assert set(summary["by_test"]) == {"A1C", "LDL"}


def test_run_end_to_end():
    result = run_lab_insights(ROWS + [{"test": "BAD", "value": 1}])
    assert result["quarantined"] == 1
    assert result["site_comparison"] is not None
    assert result["model"]["accuracy"] >= 0.8
