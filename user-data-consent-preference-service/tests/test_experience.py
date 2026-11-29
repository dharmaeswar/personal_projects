"""Tests for the server-driven UI experience builder and validator."""

import pytest

from consent.experience import (ExperienceError, build_experience,
                                validate_experience)
from consent.store import PURPOSES


def test_eu_web_experience_valid():
    experience = build_experience("EU", "web")
    assert validate_experience(experience) == []
    assert experience["experience_id"] == "consent-eu-web"
    toggles = [c for s in experience["screens"] for c in s["components"]
               if c["type"] == "toggle"]
    assert {c["purpose"] for c in toggles} == set(PURPOSES) - {"essential"}
    assert all(c["default_on"] is False for c in toggles)


def test_us_ca_defaults_on():
    experience = build_experience("US-CA", "web")
    toggles = {c["purpose"]: c for s in experience["screens"]
               for c in s["components"] if c["type"] == "toggle"}
    assert toggles["analytics"]["default_on"] is True
    assert toggles["data_sharing"]["default_on"] is False


def test_tv_splits_toggles_across_more_screens():
    web = build_experience("EU", "web")
    tv = build_experience("EU", "tv")
    assert len(tv["screens"]) > len(web["screens"])
    for screen in tv["screens"]:
        toggles = [c for c in screen["components"] if c["type"] == "toggle"]
        assert len(toggles) <= 2


def test_unknown_region_and_surface_rejected():
    with pytest.raises(ExperienceError, match="unknown region"):
        build_experience("XX", "web")
    with pytest.raises(ExperienceError, match="unknown surface"):
        build_experience("EU", "watch")


def test_validator_catches_missing_purpose():
    experience = build_experience("EU", "web")
    screen = experience["screens"][1]
    screen["components"] = [c for c in screen["components"]
                            if c.get("purpose") != "analytics"]
    problems = validate_experience(experience)
    assert any("analytics" in p and "no toggle" in p for p in problems)


def test_validator_catches_essential_toggle_and_unknown_action():
    experience = build_experience("EU", "web")
    experience["screens"][0]["components"].append(
        {"type": "toggle", "purpose": "essential", "label": "Essential"})
    experience["screens"][0]["components"].append(
        {"type": "button", "action": "explode", "label": "Boom"})
    problems = validate_experience(experience)
    assert any("essential" in p for p in problems)
    assert any("explode" in p for p in problems)


def test_validator_catches_empty_experience():
    assert validate_experience({"screens": []})
    assert validate_experience({})
