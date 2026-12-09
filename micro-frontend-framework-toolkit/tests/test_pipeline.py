from mfe.pipeline import run_pipeline


def _manifest(**overrides):
    base = {
        "remotes": [
            {
                "name": "billing",
                "version": "1.4.0",
                "exposes": {"InvoiceTable": "1.4.0"},
                "shared": {"react": "18.2.0"},
                "entry_url": "https://cdn.example.com/billing/remoteEntry.js",
            }
        ],
        "tokens": {
            "colors": {"text-primary": "#1a1a1a", "surface": "#ffffff"},
            "spacing": {"md": 16},
            "font_sizes": {"body": 14},
            "contrast_pairs": [["text-primary", "surface", False]],
        },
        "components": [
            {
                "name": "PayButton",
                "props": {"label": "string", "aria-label": "string"},
                "required": ["label"],
                "role": "button",
                "icon_only": True,
                "instances": [{"label": "Pay", "aria-label": "Pay invoice"}],
            }
        ],
        "modules": [
            {"name": "app", "size_kb": 40, "imports": ["shell", "react"]},
            {"name": "shell", "size_kb": 25, "imports": ["tokens"]},
            {"name": "tokens", "size_kb": 5, "imports": []},
            {"name": "react", "size_kb": 120, "imports": [], "shared": True},
        ],
        "entry": "app",
        "bundle_budget_kb": 250,
        "changed_module": "tokens",
        "vitals": [{"route": "/billing", "metric": "LCP", "value": 1800}],
        "type_errors": 0,
        "coverage_pct": 87.5,
    }
    base.update(overrides)
    return base


def test_clean_pipeline_passes_quality():
    report = run_pipeline(_manifest())
    assert report["registry_errors"] == []
    assert report["token_errors"] == []
    assert report["component_errors"] == []
    assert report["build"]["within_budget"] is True
    assert report["build"]["initial_kb"] == 190
    assert report["quality"]["passed"] is True


def test_hot_reload_reported():
    report = run_pipeline(_manifest())
    assert report["hot_reload"]["changed"] == "tokens"
    assert report["hot_reload"]["affected"] == ["app", "shell", "tokens"]
    assert report["hot_reload"]["estimated_ms"] == 40 + 8 * 3 + 2 * 70


def test_conflicting_remotes_surface_in_report():
    manifest = _manifest()
    manifest["remotes"].append(
        {"name": "dashboard", "version": "2.0.0", "shared": {"react": "17.0.2"}}
    )
    report = run_pipeline(manifest)
    assert len(report["registry"]["conflicts"]) == 1


def test_bad_component_blocks_quality():
    manifest = _manifest()
    manifest["components"][0]["instances"] = [{"label": "Pay"}]
    report = run_pipeline(manifest)
    assert report["component_errors"]
    assert report["quality"]["passed"] is False
    assert any("aria-label" in b for b in report["quality"]["blocking"])


def test_over_budget_vitals_flagged():
    manifest = _manifest()
    manifest["vitals"] = [{"route": "/billing", "metric": "LCP", "value": 4200}]
    report = run_pipeline(manifest)
    assert len(report["vitals_violations"]) == 1
    assert "LCP 4200" in report["vitals_violations"][0]
