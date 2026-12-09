"""End-to-end pipeline: register, validate, build, observe, gate, report.

Runs the whole framework flow for one tenant manifest: registry
contracts, design tokens, component contracts, bundle build, and the
quality gates — then emits one JSON report a developer can read.
"""

from __future__ import annotations

import json

from .build import BuildSimulator, Module, ModuleGraph
from .components import ComponentSpec, validate_instance
from .observability import FrontendObservability
from .quality import QualityGate
from .registry import MicroFrontendRegistry, RemoteApp
from .tokens import DesignTokens


def run_pipeline(manifest: dict) -> dict:
    registry = MicroFrontendRegistry()
    registry_errors: list[str] = []
    for remote_data in manifest.get("remotes", []):
        app = RemoteApp(
            name=remote_data["name"],
            version=remote_data["version"],
            exposes=remote_data.get("exposes", {}),
            shared=remote_data.get("shared", {}),
            entry_url=remote_data.get("entry_url", ""),
        )
        registry_errors.extend(registry.register(app))

    tokens = DesignTokens(
        colors=manifest.get("tokens", {}).get("colors", {}),
        spacing=manifest.get("tokens", {}).get("spacing", {}),
        font_sizes=manifest.get("tokens", {}).get("font_sizes", {}),
    )
    token_errors = tokens.validate()
    contrast = tokens.text_contrast_violations(
        [tuple(p) for p in manifest.get("tokens", {}).get("contrast_pairs", [])]
    )

    component_errors: list[str] = []
    for spec_data in manifest.get("components", []):
        spec = ComponentSpec(
            name=spec_data["name"],
            props=spec_data.get("props", {}),
            required=spec_data.get("required", []),
            role=spec_data.get("role", ""),
            icon_only=spec_data.get("icon_only", False),
        )
        for instance in spec_data.get("instances", []):
            component_errors.extend(validate_instance(spec, instance))

    graph = ModuleGraph(
        [
            Module(
                name=m["name"],
                size_kb=m["size_kb"],
                imports=m.get("imports", []),
                shared=m.get("shared", False),
            )
            for m in manifest.get("modules", [])
        ]
    )
    build = BuildSimulator(
        budget_kb=manifest.get("bundle_budget_kb", 250)
    ).build(graph, manifest.get("entry", ""))
    hot_reload = {}
    if manifest.get("changed_module") in graph.modules:
        from .build import BuildSimulator as _BS

        hot_reload = {
            "changed": manifest["changed_module"],
            "affected": graph.affected_by_change(manifest["changed_module"]),
            "estimated_ms": _BS().hot_reload_ms(graph, manifest["changed_module"]),
        }

    observability = FrontendObservability()
    for sample in manifest.get("vitals", []):
        observability.record(sample["route"], sample["metric"], sample["value"])
    for error in manifest.get("errors", []):
        observability.record_error(error["route"], error["message"])

    quality = QualityGate().evaluate(
        type_errors=manifest.get("type_errors"),
        coverage_pct=manifest.get("coverage_pct"),
        a11y_violations=(component_errors + contrast)
        if manifest.get("run_a11y", True)
        else None,
        bundle_within_budget=build.within_budget,
    )

    return {
        "registry": registry.tenant_report(),
        "registry_errors": registry_errors,
        "token_errors": token_errors,
        "contrast_violations": contrast,
        "component_errors": component_errors,
        "build": {
            "chunks": build.chunks,
            "chunk_sizes_kb": build.chunk_sizes_kb,
            "initial_kb": build.initial_kb,
            "budget_kb": build.budget_kb,
            "within_budget": build.within_budget,
            "errors": build.errors,
        },
        "hot_reload": hot_reload,
        "vitals_violations": observability.violations(),
        "errors": observability.error_summary(),
        "quality": {
            "passed": quality.passed,
            "gates": quality.gates,
            "blocking": quality.blocking,
        },
    }


def main() -> None:
    manifest = {
        "remotes": [
            {
                "name": "billing",
                "version": "1.4.0",
                "exposes": {"InvoiceTable": "1.4.0", "PayButton": "1.2.0"},
                "shared": {"react": "18.2.0", "design-system": "3.1.0"},
                "entry_url": "https://cdn.example.com/billing/remoteEntry.js",
            },
            {
                "name": "dashboard",
                "version": "2.0.1",
                "exposes": {"UsageChart": "2.0.1"},
                "shared": {"react": "18.2.0", "design-system": "3.1.0"},
                "entry_url": "https://cdn.example.com/dashboard/remoteEntry.js",
            },
        ],
        "tokens": {
            "colors": {
                "text-primary": "#1a1a1a",
                "surface": "#ffffff",
                "text-muted": "#595959",
            },
            "spacing": {"sm": 8, "md": 16, "lg": 24},
            "font_sizes": {"body": 14, "heading": 24},
            "contrast_pairs": [
                ["text-primary", "surface", False],
                ["text-muted", "surface", False],
            ],
        },
        "components": [
            {
                "name": "PayButton",
                "props": {"label": "string", "aria-label": "string", "disabled": "boolean"},
                "required": ["label"],
                "role": "button",
                "icon_only": True,
                "instances": [{"label": "Pay", "aria-label": "Pay invoice"}],
            }
        ],
        "modules": [
            {"name": "app", "size_kb": 40, "imports": ["shell", "react"]},
            {"name": "shell", "size_kb": 25, "imports": ["tokens", "react"]},
            {"name": "tokens", "size_kb": 5, "imports": []},
            {"name": "react", "size_kb": 120, "imports": [], "shared": True},
        ],
        "entry": "app",
        "bundle_budget_kb": 250,
        "changed_module": "tokens",
        "vitals": [
            {"route": "/billing", "metric": "LCP", "value": 1800},
            {"route": "/billing", "metric": "INP", "value": 120},
            {"route": "/billing", "metric": "CLS", "value": 0.05},
        ],
        "type_errors": 0,
        "coverage_pct": 87.5,
    }
    print(json.dumps(run_pipeline(manifest), indent=2))


if __name__ == "__main__":
    main()
