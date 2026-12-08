"""Software templates and plugin registry for a developer portal.

Templates scaffold a new service from a blessed starting point; the plugin
registry tracks portal extensions and their compatible portal versions.
All data is synthetic demo data.
"""

import re

TEMPLATES = {
    "spring-boot-service": {
        "description": "Java 17 Spring Boot REST service with JUnit 5 tests",
        "required_inputs": ("service_name", "owner", "java_package"),
        "files": (
            "pom.xml",
            "src/main/java/{java_package}/Application.java",
            "src/main/java/{java_package}/HealthController.java",
            "src/test/java/{java_package}/HealthControllerTest.java",
            "Dockerfile",
            ".github/workflows/ci.yml",
        ),
    },
    "react-frontend": {
        "description": "TypeScript React app with unit tests and lint config",
        "required_inputs": ("service_name", "owner"),
        "files": (
            "package.json",
            "src/App.tsx",
            "src/App.test.tsx",
            "tsconfig.json",
            ".github/workflows/ci.yml",
        ),
    },
    "python-worker": {
        "description": "Python worker with pytest suite and Dockerfile",
        "required_inputs": ("service_name", "owner"),
        "files": (
            "pyproject.toml",
            "worker/__init__.py",
            "worker/main.py",
            "tests/test_main.py",
            "Dockerfile",
        ),
    },
}

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class TemplateError(ValueError):
    """Raised for unknown templates or missing scaffold inputs."""


def scaffold(template_name, inputs):
    """Validate inputs and return the rendered file list for a template."""
    template = TEMPLATES.get(template_name)
    if template is None:
        raise TemplateError("unknown template: %s" % template_name)
    missing = [k for k in template["required_inputs"] if not inputs.get(k)]
    if missing:
        raise TemplateError("missing required inputs: " + ", ".join(missing))
    rendered = []
    for path in template["files"]:
        rendered.append(path.format(**{k: str(v) for k, v in inputs.items()}))
    return {"template": template_name, "files": rendered}


def parse_version(version):
    """Parse an x.y.z version string into a (major, minor, patch) tuple."""
    match = _VERSION_RE.match(version or "")
    if not match:
        raise ValueError("version must look like x.y.z, got: %r" % version)
    return tuple(int(g) for g in match.groups())


def version_in_range(version, minimum, maximum):
    """True when minimum <= version <= maximum (inclusive semver compare)."""
    parsed = parse_version(version)
    if minimum is not None and parsed < parse_version(minimum):
        return False
    if maximum is not None and parsed > parse_version(maximum):
        return False
    return True


class PluginRegistry:
    """Registry of portal plugins with capability and version checks."""

    def __init__(self):
        self._plugins = {}

    def register(self, plugin):
        """Store a plugin; bad versions and duplicates raise ValueError."""
        name = plugin.get("name", "")
        if not name:
            raise ValueError("plugin name is required")
        parse_version(plugin.get("version", ""))
        if plugin.get("min_portal_version") is not None:
            parse_version(plugin["min_portal_version"])
        if plugin.get("max_portal_version") is not None:
            parse_version(plugin["max_portal_version"])
        if name in self._plugins:
            raise ValueError("plugin %s is already registered" % name)
        if not plugin.get("capabilities"):
            raise ValueError("plugin %s needs at least one capability" % name)
        self._plugins[name] = dict(plugin)
        return self._plugins[name]

    def compatible(self, name, portal_version):
        """True when the plugin supports the given portal version."""
        plugin = self._plugins.get(name)
        if plugin is None:
            raise ValueError("unknown plugin: %s" % name)
        return version_in_range(
            portal_version,
            plugin.get("min_portal_version"),
            plugin.get("max_portal_version"),
        )

    def list_by_capability(self, capability):
        """Plugins offering one capability, sorted by name."""
        return sorted(
            (p for p in self._plugins.values() if capability in p["capabilities"]),
            key=lambda p: p["name"],
        )

    def count(self):
        """Number of registered plugins."""
        return len(self._plugins)
