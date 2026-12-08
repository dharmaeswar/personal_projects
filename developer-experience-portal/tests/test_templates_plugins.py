"""Tests for software templates and the plugin registry."""

import pytest

from devex_portal.templates import (
    PluginRegistry,
    TemplateError,
    parse_version,
    scaffold,
    version_in_range,
)


def test_scaffold_spring_boot_renders_package_paths():
    result = scaffold("spring-boot-service", {
        "service_name": "payments-gateway",
        "owner": "payments-platform",
        "java_package": "com.example.payments",
    })
    assert result["template"] == "spring-boot-service"
    assert "src/main/java/com.example.payments/Application.java" in result["files"]
    assert len(result["files"]) == 6


def test_scaffold_react_frontend_file_list():
    result = scaffold("react-frontend", {
        "service_name": "developer-portal", "owner": "builders-enablement"})
    assert "src/App.tsx" in result["files"]
    assert "src/App.test.tsx" in result["files"]
    assert len(result["files"]) == 5


def test_scaffold_python_worker_file_list():
    result = scaffold("python-worker", {
        "service_name": "fraud-worker", "owner": "risk-platform"})
    assert "worker/main.py" in result["files"]
    assert "tests/test_main.py" in result["files"]


def test_scaffold_unknown_template_raises():
    with pytest.raises(TemplateError, match="unknown template"):
        scaffold("rails-monolith", {"service_name": "x", "owner": "y"})


def test_scaffold_missing_input_names_the_field():
    with pytest.raises(TemplateError, match="java_package"):
        scaffold("spring-boot-service", {
            "service_name": "payments-gateway", "owner": "payments-platform"})


def test_parse_version_tuple():
    assert parse_version("1.2.3") == (1, 2, 3)
    assert parse_version("10.0.1") == (10, 0, 1)


def test_parse_version_rejects_bad_strings():
    with pytest.raises(ValueError):
        parse_version("1.2")
    with pytest.raises(ValueError):
        parse_version("v1.2.3")


def test_version_in_range_boundaries():
    assert version_in_range("1.5.0", "1.0.0", "2.0.0") is True
    assert version_in_range("1.0.0", "1.0.0", "2.0.0") is True
    assert version_in_range("2.0.0", "1.0.0", "2.0.0") is True
    assert version_in_range("0.9.9", "1.0.0", "2.0.0") is False
    assert version_in_range("2.0.1", "1.0.0", "2.0.0") is False


def test_version_in_range_open_ended():
    assert version_in_range("3.1.0", "1.0.0", None) is True
    assert version_in_range("0.5.0", None, "1.0.0") is True


PLUGIN = {
    "name": "sonar-quality",
    "version": "2.3.0",
    "capabilities": ["code-quality", "security-scan"],
    "min_portal_version": "1.0.0",
    "max_portal_version": "2.0.0",
}


def test_plugin_register_and_compatible():
    registry = PluginRegistry()
    registry.register(dict(PLUGIN))
    assert registry.compatible("sonar-quality", "1.4.2") is True
    assert registry.compatible("sonar-quality", "2.0.1") is False
    assert registry.compatible("sonar-quality", "0.9.0") is False


def test_plugin_duplicate_rejected():
    registry = PluginRegistry()
    registry.register(dict(PLUGIN))
    with pytest.raises(ValueError, match="already registered"):
        registry.register(dict(PLUGIN))


def test_plugin_bad_version_rejected():
    registry = PluginRegistry()
    with pytest.raises(ValueError):
        registry.register(dict(PLUGIN, version="2.3"))


def test_plugin_without_capabilities_rejected():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="capability"):
        registry.register(dict(PLUGIN, capabilities=[]))


def test_plugin_unknown_compatible_raises():
    with pytest.raises(ValueError, match="unknown plugin"):
        PluginRegistry().compatible("missing-plugin", "1.0.0")


def test_list_by_capability_sorted():
    registry = PluginRegistry()
    registry.register(dict(PLUGIN, name="zeta-scan"))
    registry.register(dict(PLUGIN, name="alpha-scan"))
    registry.register(dict(PLUGIN, name="other",
                           capabilities=["deploy"]))
    names = [p["name"] for p in registry.list_by_capability("code-quality")]
    assert names == ["alpha-scan", "zeta-scan"]
