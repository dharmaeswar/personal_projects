from graphics_perf_validation.triage import detect_regression, classify_bottleneck, triage


def _stats(p95, mean=None):
    return {"p95_ms": p95, "mean_ms": mean if mean is not None else p95,
            "breakdown_ms": {"vertex_ms": 0.1, "fragment_ms": 6.0,
                             "memory_ms": 0.1, "setup_ms": 0.35},
            "workload": "scene-light", "environment": "integrated"}


def test_no_regression_when_identical():
    r = detect_regression(_stats(10.0), _stats(10.0))
    assert r["regressed"] is False
    assert r["change_pct"] == 0.0


def test_regression_flagged_above_threshold():
    r = detect_regression(_stats(10.6), _stats(10.0))
    assert r["regressed"] is True
    assert r["change_pct"] == 6.0


def test_no_regression_below_threshold():
    r = detect_regression(_stats(10.4), _stats(10.0))
    assert r["regressed"] is False
    assert r["change_pct"] == 4.0


def test_missing_baseline_returns_none():
    assert detect_regression(_stats(10.0), {}) is None


def test_classify_fragment_bound():
    # fragment 6.0 of 6.55 total = 91.6% -> fragment compute-bound.
    label = classify_bottleneck({"vertex_ms": 0.1, "fragment_ms": 6.0,
                                 "memory_ms": 0.1, "setup_ms": 0.35})
    assert "fragment (shader) compute-bound" in label
    assert "92%" in label


def test_classify_mixed_when_no_majority():
    # vertex 4.0 and fragment 4.0 of 9.35 total = 42.8% each -> mixed.
    label = classify_bottleneck({"vertex_ms": 4.0, "fragment_ms": 4.0,
                                 "memory_ms": 1.0, "setup_ms": 0.35})
    assert label.startswith("mixed:")


def test_triage_returns_one_finding_per_cell():
    results = {("scene-light", "integrated"): _stats(10.0)}
    findings = triage(results, {("scene-light", "integrated"): _stats(10.0)})
    assert len(findings) == 1
    assert findings[0]["workload"] == "scene-light"
    assert findings[0]["regression"]["regressed"] is False
    assert "fragment" in findings[0]["bottleneck"]
