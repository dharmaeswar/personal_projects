"""CLI for the worker authoring toolkit: scaffold, validate, bundle, test, ci."""

from __future__ import annotations

import argparse
import json
import sys

from .bundler import bundle
from .config import validate_config
from .devtools import LocalDevServer, generate_ci, run_test_suite
from .frameworks import FetchAdapter
from .scaffold import scaffold


def _load_config(path: str):
    # Minimal TOML-ish reader for the scaffolded worker.toml shape:
    # key = "value" lines plus [[routes]] / [[kv_namespaces]] tables.
    raw: dict = {"routes": [], "kv_namespaces": [], "queues": [], "vars": {}}
    table = None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[[") and line.endswith("]]"):
                table = line[2:-2].strip()
                raw.setdefault(table, []).append({})
                continue
            if "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if table and isinstance(raw.get(table), list) and raw[table]:
                    raw[table][-1][key] = value
                else:
                    try:
                        raw[key] = int(value)
                    except ValueError:
                        raw[key] = value
    return raw


def cmd_scaffold(args) -> int:
    written, errors = scaffold(args.name, args.framework, args.dir)
    if errors:
        print("error: " + "; ".join(errors), file=sys.stderr)
        return 1
    print(f"scaffolded {args.name} ({args.framework}) in {args.dir}:")
    for f in written:
        print(f"  {f}")
    return 0


def cmd_validate(args) -> int:
    config, errors = validate_config(_load_config(args.config))
    if errors:
        print("config invalid:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"config valid: {config.name} ({config.main}, "
          f"{len(config.routes)} route(s), {len(config.kv_namespaces)} KV binding(s))")
    return 0


def cmd_bundle(args) -> int:
    modules = {}
    with open(args.entry, encoding="utf-8") as fh:
        modules[args.entry] = fh.read()
    result, errors = bundle(args.entry, modules, size_budget_bytes=args.budget)
    if errors:
        print("bundle failed:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"bundle ok: {len(result.modules)} module(s), {result.size_bytes} bytes")
    return 0


def cmd_test(args) -> int:
    def handler(request):
        from .frameworks import Response
        if request.path == "/health":
            return Response(status=200, body="ok")
        return Response(status=404, body="not found")

    server = LocalDevServer(FetchAdapter(handler))
    cases = [
        {"name": "health ok", "method": "GET", "path": "/health",
         "expect_status": 200, "expect_body": "ok"},
        {"name": "unknown route 404", "method": "GET", "path": "/nope",
         "expect_status": 404},
    ]
    result = run_test_suite(server, cases)
    print(f"tests: {result['passed']}/{result['total']} passed")
    for r in result["results"]:
        if not r["passed"]:
            print(f"  FAIL {r['name']}: {'; '.join(r['problems'])}")
    print(server.metrics.dashboard())
    return 0 if result["failed"] == 0 else 1


def cmd_ci(args) -> int:
    text, errors = generate_ci(args.config, args.stages)
    if errors:
        print("error: " + "; ".join(errors), file=sys.stderr)
        return 1
    print(text)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="workbench")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scaffold", help="create a starter worker project")
    p.add_argument("name")
    p.add_argument("--framework", default="fetch",
                   choices=["fetch", "hono", "express"])
    p.add_argument("--dir", default=".")
    p.set_defaults(func=cmd_scaffold)

    p = sub.add_parser("validate", help="validate a worker.toml config")
    p.add_argument("--config", default="worker.toml")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("bundle", help="bundle a worker entry file")
    p.add_argument("--entry", required=True)
    p.add_argument("--budget", type=int, default=1_000_000)
    p.set_defaults(func=cmd_bundle)

    p = sub.add_parser("test", help="run the built-in smoke tests")
    p.add_argument("--config", default="worker.toml")
    p.set_defaults(func=cmd_test)

    p = sub.add_parser("ci", help="print a CI workflow for the worker")
    p.add_argument("--config", default="worker.toml")
    p.add_argument("--stages", nargs="+",
                   default=["install", "build", "test"])
    p.set_defaults(func=cmd_ci)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
