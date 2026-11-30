"""Tests for project scaffolding."""

import os

from workbench.scaffold import scaffold


def test_scaffold_fetch_writes_expected_files(tmp_path):
    target = str(tmp_path / "my-worker")
    written, errors = scaffold("my-worker", "fetch", target)
    assert errors == []
    assert "src/index.js" in written
    assert "worker.toml" in written
    assert os.path.exists(os.path.join(target, "worker.toml"))
    with open(os.path.join(target, "worker.toml")) as fh:
        assert 'name = "my-worker"' in fh.read()


def test_scaffold_hono_template_uses_hono(tmp_path):
    target = str(tmp_path / "hono-worker")
    written, errors = scaffold("hono-worker", "hono", target)
    assert errors == []
    with open(os.path.join(target, "src/index.js")) as fh:
        assert "Hono" in fh.read()


def test_scaffold_unknown_framework_rejected(tmp_path):
    written, errors = scaffold("x", "fastify", str(tmp_path / "x"))
    assert written == []
    assert any("fastify" in e for e in errors)


def test_scaffold_refuses_existing_directory(tmp_path):
    target = str(tmp_path / "exists")
    os.makedirs(target)
    written, errors = scaffold("x", "fetch", target)
    assert written == []
    assert any("already exists" in e for e in errors)
