"""Tests for the micro-frontend registry: routes, shell compat, singletons."""

import pytest

from devex_portal.micro_frontends import (
    MfeError,
    MfeRegistry,
    PortalShell,
    routes_overlap,
)

_SHARED = {"react": "18.2.0", "react-dom": "18.2.0", "design-system": "4.1.0"}


def _mfe(**overrides):
    mfe = {
        "name": "api-explorer",
        "route": "/portal/api-explorer",
        "remote_entry": "https://cdn.example.com/api-explorer/remoteEntry.js",
        "owner": "developer-platform",
        "min_shell_version": "2.0.0",
        "max_shell_version": "2.9.9",
        "shared_deps": dict(_SHARED),
    }
    mfe.update(overrides)
    return mfe


def _shell(**overrides):
    kwargs = {"version": "2.4.0", "shared_deps": dict(_SHARED)}
    kwargs.update(overrides)
    return PortalShell(**kwargs)


def test_mfe_valid():
    from devex_portal.micro_frontends import validate_mfe
    assert validate_mfe(_mfe()) == []


def test_bad_name_route_entry_flagged():
    from devex_portal.micro_frontends import validate_mfe
    problems = validate_mfe(_mfe(name="Bad", route="/",
                                 remote_entry="http://x/remote.js"))
    assert len(problems) == 3


def test_bad_shell_bounds_flagged():
    from devex_portal.micro_frontends import validate_mfe
    assert any("min_shell_version" in p
               for p in validate_mfe(_mfe(min_shell_version="2.0")))


def test_routes_overlap():
    assert routes_overlap("/portal/apps", "/portal/apps") is True
    assert routes_overlap("/portal/apps", "/portal/apps/detail") is True
    assert routes_overlap("/portal/apps/detail", "/portal/apps") is True
    assert routes_overlap("/portal/apps", "/portal/docs") is False
    assert routes_overlap("/portal/apps", "/portal/apps2") is False


def test_register_and_get():
    registry = MfeRegistry()
    registry.register(_mfe())
    assert registry.get("api-explorer")["route"] == "/portal/api-explorer"
    assert registry.get("missing") is None


def test_register_duplicate_name_rejected():
    registry = MfeRegistry()
    registry.register(_mfe())
    with pytest.raises(MfeError):
        registry.register(_mfe())


def test_register_overlapping_route_rejected():
    registry = MfeRegistry()
    registry.register(_mfe())
    with pytest.raises(MfeError):
        registry.register(_mfe(name="api-detail",
                               route="/portal/api-explorer/detail"))


def test_register_sibling_route_allowed():
    registry = MfeRegistry()
    registry.register(_mfe())
    registry.register(_mfe(name="api-docs", route="/portal/api-docs"))
    assert registry.count() == 2


def test_list_by_owner():
    registry = MfeRegistry()
    registry.register(_mfe())
    registry.register(_mfe(name="onboarding", route="/portal/onboarding",
                           owner="growth-team"))
    assert [m["name"] for m in registry.list_by_owner("growth-team")] == [
        "onboarding"]


def test_shell_compatible_mfe():
    assert _shell().check_mfe(_mfe()) == []


def test_shell_version_below_minimum():
    problems = _shell(version="1.9.0").check_mfe(_mfe())
    assert problems == ["shell 1.9.0 is below MFE minimum 2.0.0"]


def test_shell_version_above_maximum():
    problems = _shell(version="3.0.0").check_mfe(_mfe())
    assert problems == ["shell 3.0.0 is above MFE maximum 2.9.9"]


def test_react_version_mismatch_is_a_problem():
    shared = dict(_SHARED, react="17.0.2")
    problems = _shell().check_mfe(_mfe(shared_deps=shared))
    assert problems == ["singleton dep react mismatch: shell 18.2.0, MFE 17.0.2"]


def test_missing_singleton_dep_is_a_problem():
    shared = {"react": "18.2.0", "react-dom": "18.2.0"}
    problems = _shell().check_mfe(_mfe(shared_deps=shared))
    assert problems == ["MFE does not declare singleton dep design-system"]


def test_shell_missing_pinned_dep_is_a_problem():
    shell = _shell(shared_deps={"react": "18.2.0"})
    problems = shell.check_mfe(_mfe())
    assert "shell does not pin singleton dep react-dom" in problems
    assert "shell does not pin singleton dep design-system" in problems


def test_check_all_verdicts():
    registry = MfeRegistry()
    registry.register(_mfe())
    registry.register(_mfe(name="legacy-docs", route="/portal/legacy-docs",
                           shared_deps=dict(_SHARED, react="17.0.2")))
    verdicts = registry.check_all(_shell())
    assert verdicts == [
        {"name": "api-explorer", "compatible": True, "problems": []},
        {"name": "legacy-docs", "compatible": False,
         "problems": ["singleton dep react mismatch: shell 18.2.0, MFE 17.0.2"]},
    ]
