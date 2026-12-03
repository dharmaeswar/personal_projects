"""Tests for shared context standards (AGENTS.md / CLAUDE.md)."""

from deployment_guardrails.context_standards import (
    REQUIRED_SECTIONS,
    adoption_report,
    check_context,
    generate_starter,
)

FULL = """# checkout-api

## Overview
Checkout service.

## Build
```bash
make build
```

## Test
```bash
pytest -q
```

## Deploy
```bash
make deploy
```

## Ownership
Owner: payments-team.
"""


def test_full_context_file_passes_with_100():
    result = check_context(FULL, "checkout-api")
    assert result["verdict"] == "PASS"
    assert result["score"] == 100
    assert result["missing_sections"] == []
    assert result["stale_refs"] == []


def test_missing_sections_cost_20_points_each():
    text = "# svc\n\n## Overview\nx\n\n## Build\nx\n"
    result = check_context(text, "svc")
    assert result["missing_sections"] == ["Test", "Deploy", "Ownership"]
    assert result["score"] == 40
    assert result["verdict"] == "NEEDS_WORK"


def test_empty_context_file_scores_zero():
    result = check_context("", "svc")
    assert result["score"] == 0
    assert result["missing_sections"] == REQUIRED_SECTIONS


def test_retired_service_reference_is_stale():
    text = FULL + "\nCalls legacy-billing for refunds.\n"
    result = check_context(text, "checkout-api", retired_names=["legacy-billing"])
    assert result["verdict"] == "NEEDS_WORK"
    assert any("legacy-billing" in r for r in result["stale_refs"])
    assert result["score"] == 90


def test_missing_file_reference_is_stale():
    text = FULL + "\nSee file://deploy/old-plan.yaml for the rollout.\n"
    result = check_context(text, "checkout-api",
                           known_files=["deploy/plan.yaml"])
    assert any("old-plan.yaml" in r for r in result["stale_refs"])
    assert result["score"] == 90


def test_known_file_reference_is_not_stale():
    text = FULL + "\nSee file://deploy/plan.yaml for the rollout.\n"
    result = check_context(text, "checkout-api",
                           known_files=["deploy/plan.yaml"])
    assert result["stale_refs"] == []
    assert result["verdict"] == "PASS"


def test_heading_match_is_case_insensitive():
    text = FULL.replace("## Overview", "## OVERVIEW")
    assert check_context(text, "checkout-api")["verdict"] == "PASS"


def test_generated_starter_passes_its_own_check():
    starter = generate_starter("search-api", "search-team",
                               "make build", "pytest -q", "make deploy")
    result = check_context(starter, "search-api")
    assert result["verdict"] == "PASS"
    assert result["score"] == 100
    assert "search-team" in starter
    assert "pytest -q" in starter


def test_generated_starter_has_all_five_sections():
    starter = generate_starter("svc", "team", "b", "t", "d")
    for section in REQUIRED_SECTIONS:
        assert f"## {section}" in starter


def test_adoption_report_counts_passing_repos():
    checks = [
        {"service": "a", "score": 100, "verdict": "PASS"},
        {"service": "b", "score": 60, "verdict": "NEEDS_WORK"},
        {"service": "c", "score": 100, "verdict": "PASS"},
    ]
    report = adoption_report(checks)
    assert report["total_repos"] == 3
    assert report["passing_repos"] == 2
    assert report["adoption_pct"] == 66.7
    assert report["needs_work"] == ["b"]
    assert report["average_score"] == 86.7


def test_adoption_report_empty_input_is_zero():
    report = adoption_report([])
    assert report["total_repos"] == 0
    assert report["adoption_pct"] == 0.0
    assert report["needs_work"] == []
