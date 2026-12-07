"""Tests for ops/sdk_compat.py — SDK compatibility and upgrade paths."""

import pytest

from ops.sdk_compat import (
    SdkField,
    SdkRelease,
    Consumer,
    SdkRegistry,
    compatibility_check,
    compare_versions,
    migration_guidance,
    parse_version,
    upgrade_path,
)


def _release(version, fields, deprecated=None):
    return SdkRelease(
        sdk="platform-sdk",
        version=version,
        fields=[SdkField(name, req) for name, req in fields],
        deprecated=list(deprecated or []),
    )


# ---------------------------------------------------------------- versions

def test_parse_version_accepts_plain_semver():
    assert parse_version("2.4.1") == (2, 4, 1)


def test_parse_version_rejects_bad_input():
    with pytest.raises(ValueError):
        parse_version("2.4")
    with pytest.raises(ValueError):
        parse_version("v2.4.1")
    with pytest.raises(ValueError):
        parse_version("latest")


def test_compare_versions_orders_major_minor_patch():
    assert compare_versions("1.0.0", "2.0.0") == -1
    assert compare_versions("1.10.0", "1.9.0") == 1
    assert compare_versions("1.2.3", "1.2.3") == 0


# ------------------------------------------------------- compatibility check

def test_adding_optional_field_is_compatible():
    old = _release("1.0.0", [("token", True)])
    new = _release("1.1.0", [("token", True), ("timeout", False)])
    verdict = compatibility_check(old, new)
    assert verdict["breaking"] is False
    assert verdict["added_fields"] == ["timeout"]


def test_removing_required_field_is_breaking():
    old = _release("1.0.0", [("token", True), ("region", True)])
    new = _release("2.0.0", [("token", True)])
    verdict = compatibility_check(old, new)
    assert verdict["breaking"] is True
    assert any("removed required field region" in r for r in verdict["reasons"])


def test_optional_to_required_is_breaking():
    old = _release("1.0.0", [("token", False)])
    new = _release("1.1.0", [("token", True)])
    verdict = compatibility_check(old, new)
    assert verdict["breaking"] is True
    assert any("optional to required" in r for r in verdict["reasons"])


def test_dropping_deprecated_optional_field_in_major_is_compatible():
    old = _release("1.0.0", [("token", True), ("legacy_mode", False)], deprecated=["legacy_mode"])
    new = _release("2.0.0", [("token", True)])
    verdict = compatibility_check(old, new)
    assert verdict["breaking"] is False


def test_major_bump_with_only_additions_is_compatible():
    old = _release("1.0.0", [("token", True)])
    new = _release("2.0.0", [("token", True), ("timeout", False)])
    verdict = compatibility_check(old, new)
    assert verdict["breaking"] is False


def test_major_bump_with_removed_required_field_is_breaking():
    old = _release("1.0.0", [("token", True), ("region", True)])
    new = _release("2.0.0", [("token", True)])
    verdict = compatibility_check(old, new)
    assert verdict["breaking"] is True
    assert any("removed required field region" in r for r in verdict["reasons"])


def test_identical_surface_is_compatible():
    old = _release("1.0.0", [("token", True)])
    new = _release("1.0.1", [("token", True)])
    assert compatibility_check(old, new)["breaking"] is False


# ---------------------------------------------------------------- registry

def _registry():
    registry = SdkRegistry()
    registry.register(_release("1.0.0", [("token", True)]))
    registry.register(_release("1.1.0", [("token", True), ("timeout", False)]))
    registry.register(_release("2.0.0", [("token", True)]))
    return registry


def test_registry_latest_is_highest_version():
    assert _registry().latest("platform-sdk").version == "2.0.0"


def test_registry_rejects_duplicate_version():
    registry = _registry()
    with pytest.raises(ValueError):
        registry.register(_release("1.0.0", [("token", True)]))


def test_registry_latest_raises_for_unknown_sdk():
    with pytest.raises(KeyError):
        SdkRegistry().latest("missing-sdk")


def test_consumers_behind_lists_oldest_pin_first():
    registry = _registry()
    registry.add_consumer(Consumer("svc-b", "platform-sdk", "1.1.0"))
    registry.add_consumer(Consumer("svc-a", "platform-sdk", "1.0.0"))
    registry.add_consumer(Consumer("svc-c", "platform-sdk", "2.0.0"))
    behind = registry.consumers_behind("platform-sdk")
    assert [c.name for c in behind] == ["svc-a", "svc-b"]


def test_add_consumer_rejects_unknown_pinned_version():
    registry = _registry()
    with pytest.raises(KeyError):
        registry.add_consumer(Consumer("svc-x", "platform-sdk", "9.9.9"))


# ------------------------------------------------------------- upgrade path

def test_upgrade_path_walks_every_intermediate_release():
    path = upgrade_path(_registry(), "platform-sdk", "1.0.0", "2.0.0")
    assert [s["to"] for s in path["steps"]] == ["1.1.0", "2.0.0"]
    assert path["breaking_steps"] == 1
    assert path["safe"] is False


def test_upgrade_path_safe_when_no_breaking_step():
    registry = SdkRegistry()
    registry.register(_release("1.0.0", [("token", True)]))
    registry.register(_release("1.1.0", [("token", True), ("timeout", False)]))
    path = upgrade_path(registry, "platform-sdk", "1.0.0", "1.1.0")
    assert path["safe"] is True
    assert path["breaking_steps"] == 0


def test_upgrade_path_rejects_downgrade_and_unknown_versions():
    registry = _registry()
    with pytest.raises(ValueError):
        upgrade_path(registry, "platform-sdk", "2.0.0", "1.0.0")
    with pytest.raises(KeyError):
        upgrade_path(registry, "platform-sdk", "1.0.0", "3.0.0")


# -------------------------------------------------------- migration guidance

def test_guidance_for_current_consumer_needs_no_action():
    registry = _registry()
    consumer = Consumer("svc-c", "platform-sdk", "2.0.0")
    result = migration_guidance(registry, consumer)
    assert result["status"] == "current"
    assert "no action needed" in result["guidance"]


def test_guidance_for_safe_upgrade_names_the_path():
    registry = SdkRegistry()
    registry.register(_release("1.0.0", [("token", True)]))
    registry.register(_release("1.1.0", [("token", True), ("timeout", False)]))
    result = migration_guidance(registry, Consumer("svc-a", "platform-sdk", "1.0.0"))
    assert result["status"] == "behind"
    assert result["breaking_reasons"] == []
    assert "Safe to upgrade" in result["guidance"]


def test_guidance_for_breaking_upgrade_lists_reasons():
    result = migration_guidance(_registry(), Consumer("svc-a", "platform-sdk", "1.0.0"))
    assert result["status"] == "behind"
    assert result["breaking_reasons"]
    assert "requires code changes first" in result["guidance"]
    assert "removed non-deprecated optional field timeout" in result["guidance"]
