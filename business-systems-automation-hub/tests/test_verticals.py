"""Tests for the mid-market verticals onboarding module (Dec 2026 update)."""
import pytest

from bizhub.verticals import (
    TEMPLATES,
    VerticalOnboardingService,
    suggest_field_mapping,
)

CONSTRUCTION_PROFILE = {
    "company_name": "Acme Builders LLC",
    "license_number": "LIC-100",
    "job_costing_method": "actual",
}


def test_templates_cover_four_verticals():
    assert sorted(TEMPLATES) == [
        "construction", "manufacturing", "professional_services", "retail",
    ]


def test_onboard_enables_vertical_features_and_accounts():
    svc = VerticalOnboardingService()
    record = svc.onboard("c1", "construction", CONSTRUCTION_PROFILE)
    assert "job_costing" in record.features
    assert "retainage_receivable" in record.chart_of_accounts
    assert svc.feature_enabled("c1", "progress_billing")
    assert not svc.feature_enabled("c1", "pos_sync")  # retail-only feature


def test_onboard_missing_required_field_rejected():
    svc = VerticalOnboardingService()
    with pytest.raises(ValueError, match="license_number"):
        svc.onboard("c2", "construction", {"company_name": "No License Co"})


def test_onboard_unknown_vertical_rejected():
    svc = VerticalOnboardingService()
    with pytest.raises(ValueError, match="unknown industry"):
        svc.onboard("c3", "space_tourism", {"company_name": "Orbit Co"})


def test_onboard_is_idempotent_per_company():
    svc = VerticalOnboardingService()
    first = svc.onboard("c1", "construction", CONSTRUCTION_PROFILE)
    replay = svc.onboard("c1", "construction", CONSTRUCTION_PROFILE)
    assert replay is first
    assert len(svc.companies) == 1


def test_onboard_same_company_other_vertical_rejected():
    svc = VerticalOnboardingService()
    svc.onboard("c1", "construction", CONSTRUCTION_PROFILE)
    with pytest.raises(ValueError, match="already onboarded"):
        svc.onboard("c1", "retail", {
            "company_name": "Acme", "store_count": 3, "inventory_method": "fifo",
        })


def test_field_mapping_maps_legacy_names_and_reports_gaps():
    result = suggest_field_mapping(
        ["Business Name", "Contractor License", "Favorite Color"], "construction"
    )
    assert result["mapped"]["Business Name"] == "company_name"
    assert result["mapped"]["Contractor License"] == "license_number"
    assert result["unmapped"] == ["Favorite Color"]
    assert result["missing_required"] == ["job_costing_method"]


def test_field_mapping_unknown_vertical_rejected():
    with pytest.raises(ValueError, match="unknown industry"):
        suggest_field_mapping(["company"], "space_tourism")


def test_rest_dispatch_onboard_and_fetch():
    svc = VerticalOnboardingService()
    status, payload = svc.handle(
        "POST", "/verticals/construction/onboard",
        {"company_id": "c9", "profile": CONSTRUCTION_PROFILE},
    )
    assert status == 201
    assert payload["industry"] == "construction"
    status, payload = svc.handle("GET", "/companies/c9")
    assert status == 200 and "job_costing" in payload["features"]


def test_rest_dispatch_errors_are_status_codes_not_exceptions():
    svc = VerticalOnboardingService()
    assert svc.handle("GET", "/companies/nope")[0] == 404
    assert svc.handle("DELETE", "/verticals")[0] == 404
    status, payload = svc.handle(
        "POST", "/verticals/construction/onboard", {"profile": {}}
    )
    assert status == 400 and "company_id" in payload["error"]
    status, payload = svc.handle(
        "POST", "/verticals/construction/onboard",
        {"company_id": "c10", "profile": {"company_name": "X"}},
    )
    assert status == 422 and "license_number" in payload["error"]


def test_rest_dispatch_list_and_map_fields():
    svc = VerticalOnboardingService()
    status, payload = svc.handle("GET", "/verticals")
    assert status == 200 and "retail" in payload["verticals"]
    status, payload = svc.handle(
        "POST", "/verticals/retail/map-fields",
        {"fields": ["Company", "Number of Stores", "Inventory Method"]},
    )
    assert status == 200
    assert payload["missing_required"] == []
