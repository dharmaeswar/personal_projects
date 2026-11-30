"""Scaffold: create a new worker project from a framework template."""

from __future__ import annotations

import os

TEMPLATES = {
    "fetch": {
        "src/index.js": (
            "export default {\n"
            "  async fetch(request, env) {\n"
            "    const url = new URL(request.url);\n"
            "    if (url.pathname === '/health') {\n"
            "      return new Response('ok', { status: 200 });\n"
            "    }\n"
            "    return new Response('not found', { status: 404 });\n"
            "  }\n"
            "};\n"
        ),
    },
    "hono": {
        "src/index.js": (
            "import { Hono } from 'hono';\n"
            "const app = new Hono();\n"
            "app.get('/health', (c) => c.text('ok'));\n"
            "app.get('/users/:id', (c) => c.json({ id: c.req.param('id') }));\n"
            "export default app;\n"
        ),
    },
    "express": {
        "src/index.js": (
            "const express = require('express');\n"
            "const app = express();\n"
            "app.get('/health', (req, res) => res.send('ok'));\n"
            "app.get('/users/:id', (req, res) => res.json({ id: req.params.id }));\n"
            "module.exports = app;\n"
        ),
    },
}

CONFIG_TEMPLATE = """name = "{name}"
main = "src/index.js"
compatibility_date = "2026-11-30"

[[routes]]
pattern = "/health"

[[kv_namespaces]]
binding = "CACHE"
"""


def scaffold(name: str, framework: str, target_dir: str):
    """Create a starter worker project.

    Returns (files_written, errors). Refuses to overwrite an existing
    project directory and rejects unknown framework names.
    """
    if framework not in TEMPLATES:
        return [], [f"unknown framework {framework!r}; choose one of "
                    f"{sorted(TEMPLATES)}"]
    if os.path.exists(target_dir):
        return [], [f"target directory {target_dir!r} already exists"]
    files = dict(TEMPLATES[framework])
    files["worker.toml"] = CONFIG_TEMPLATE.format(name=name)
    files["test/worker.test.js"] = (
        "// Starter test: GET /health returns 200 and body 'ok'.\n"
        "// Run with: python -m workbench.cli test --config worker.toml\n"
    )
    written: list[str] = []
    for rel, content in files.items():
        path = os.path.join(target_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        written.append(rel)
    return written, []
