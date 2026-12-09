"""Command line for the Developer Experience Portal demo.

Commands: catalog-add, catalog-list, template-scaffold, plugin-register,
gate-evaluate, slo-check, api-register, mfe-register. Reads and writes
JSON; exit 0 on success, 1 on a failed gate, SLO or MFE compat check,
2 on bad input. All data is synthetic.
"""

import argparse
import json
import sys

from devex_portal.api_catalog import ApiCatalog, fetch_plan
from devex_portal.catalog import ServiceCatalog
from devex_portal.micro_frontends import MfeRegistry, PortalShell
from devex_portal.pipelines import PipelineRun, QualityGate
from devex_portal.slo import SloChecker, load_test_summary
from devex_portal.templates import PluginRegistry, scaffold


def _emit(payload, code=0):
    print(json.dumps(payload, indent=2))
    return code


def _load_json_file(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def build_parser():
    parser = argparse.ArgumentParser(prog="devex-portal")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("catalog-add", help="register one service")
    add.add_argument("--file", required=True, help="JSON file with one service")

    lst = sub.add_parser("catalog-list", help="list registered services")
    lst.add_argument("--file", required=True, help="JSON file with a catalog")
    lst.add_argument("--owner", help="filter by owner team")
    lst.add_argument("--lifecycle", help="filter by lifecycle")

    scaf = sub.add_parser("template-scaffold", help="scaffold a service")
    scaf.add_argument("template", help="template name")
    scaf.add_argument("--input", action="append", default=[],
                      help="key=value input, repeatable")

    plug = sub.add_parser("plugin-register", help="register one plugin")
    plug.add_argument("--file", required=True, help="JSON file with one plugin")
    plug.add_argument("--portal-version", default="1.0.0")

    gate = sub.add_parser("gate-evaluate", help="evaluate a pipeline run")
    gate.add_argument("--file", required=True, help="JSON file with one run")
    gate.add_argument("--min-coverage", type=int, default=80)

    slo = sub.add_parser("slo-check", help="check latency and error rate")
    slo.add_argument("--p95-ms", type=float, required=True)
    slo.add_argument("--error-rate-pct", type=float, required=True)
    slo.add_argument("--p95-target-ms", type=float, default=250)
    slo.add_argument("--error-target-pct", type=float, default=1.0)

    api = sub.add_parser("api-register", help="register one API endpoint")
    api.add_argument("--file", required=True, help="JSON file with one endpoint")

    mfe = sub.add_parser("mfe-register", help="register one micro-frontend")
    mfe.add_argument("--file", required=True, help="JSON file with one MFE")
    mfe.add_argument("--shell-version", required=True)
    mfe.add_argument("--shared-dep", action="append", default=[],
                     help="dep=version pinned by the shell, repeatable")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "catalog-add":
            catalog = ServiceCatalog()
            service = catalog.register(_load_json_file(args.file))
            return _emit({"registered": service})
        if args.command == "catalog-list":
            catalog = ServiceCatalog.from_json(
                json.dumps(_load_json_file(args.file)))
            services = catalog._services.values()
            if args.owner:
                services = [s for s in services if s["owner"] == args.owner]
            if args.lifecycle:
                services = [s for s in services
                            if s["lifecycle"] == args.lifecycle]
            return _emit({"services": sorted(services, key=lambda s: s["name"])})
        if args.command == "template-scaffold":
            inputs = {}
            for item in args.input:
                key, _, value = item.partition("=")
                if not key or not value:
                    raise ValueError("inputs look like key=value, got: %r" % item)
                inputs[key] = value
            return _emit(scaffold(args.template, inputs))
        if args.command == "plugin-register":
            registry = PluginRegistry()
            plugin = registry.register(_load_json_file(args.file))
            ok = registry.compatible(plugin["name"], args.portal_version)
            return _emit({"registered": plugin,
                          "compatible_with_portal": ok})
        if args.command == "gate-evaluate":
            data = _load_json_file(args.file)
            run = PipelineRun(
                data["service"], data["run_id"], data.get("unit"),
                data.get("integration"), data.get("e2e"),
                data.get("coverage_pct", 0), data.get("critical_vulns", 0))
            result = QualityGate(args.min_coverage).evaluate(run)
            return _emit(result, 0 if result["verdict"] == "PASS" else 1)
        if args.command == "slo-check":
            result = SloChecker(
                args.p95_target_ms, args.error_target_pct).check(
                    args.p95_ms, args.error_rate_pct)
            return _emit(result, 0 if result["verdict"] == "PASS" else 1)
        if args.command == "api-register":
            catalog = ApiCatalog()
            endpoint = catalog.register(_load_json_file(args.file))
            return _emit({"registered": endpoint,
                          "fetch_plan": fetch_plan(endpoint)})
        if args.command == "mfe-register":
            registry = MfeRegistry()
            mfe = registry.register(_load_json_file(args.file))
            pinned = {}
            for item in args.shared_dep:
                key, _, value = item.partition("=")
                if not key or not value:
                    raise ValueError("shared deps look like dep=version, got: %r" % item)
                pinned[key] = value
            shell = PortalShell(args.shell_version, pinned)
            problems = shell.check_mfe(mfe)
            return _emit({"registered": mfe, "compatible": not problems,
                          "problems": problems}, 0 if not problems else 1)
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
