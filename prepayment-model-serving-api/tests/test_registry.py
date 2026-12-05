"""Tests for the versioned registry: champion default, pinning, unknowns."""

import pytest

from prepayment_serving.registry import ModelRegistry

FEATURES = {"loan_age_months": 36, "wac": 7.5, "current_rate": 6.0,
            "ltv": 0.80, "fico": 720}


def test_champion_is_v2_and_versions_listed_champion_first():
    registry = ModelRegistry()
    assert registry.champion_version == "v2"
    assert registry.versions() == ["v2", "v1"]


def test_no_version_pins_champion():
    registry = ModelRegistry()
    version, cpr = registry.score(None, FEATURES)
    assert version == "v2"
    assert cpr == pytest.approx(0.075239, abs=1e-6)


def test_v1_pins_the_psa_challenger():
    registry = ModelRegistry()
    version, cpr = registry.score("v1", FEATURES)
    assert version == "v1"
    assert cpr == pytest.approx(0.06)


def test_unknown_version_rejected():
    registry = ModelRegistry()
    with pytest.raises(KeyError):
        registry.score("v9", FEATURES)


def test_describe_names_roles():
    registry = ModelRegistry()
    assert registry.describe("v2")["role"] == "champion"
    assert registry.describe("v1")["role"] == "challenger"
