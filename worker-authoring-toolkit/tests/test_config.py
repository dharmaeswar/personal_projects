"""Tests for worker config validation."""

from workbench.config import validate_config


def base_config(**overrides):
    cfg = {
        "name": "my-worker",
        "main": "src/index.ts",
        "compatibility_date": "2026-11-30",
        "routes": [{"pattern": "/health"}],
        "kv_namespaces": [{"binding": "CACHE"}],
        "queues": [{"binding": "TASKS"}],
        "cpu_ms": 10_000,
        "memory_mb": 128,
    }
    cfg.update(overrides)
    return cfg


def test_valid_config_passes():
    config, errors = validate_config(base_config())
    assert errors == []
    assert config.name == "my-worker"
    assert config.main == "src/index.ts"
    assert len(config.routes) == 1
    assert config.kv_namespaces[0]["binding"] == "CACHE"


def test_bad_name_rejected():
    _, errors = validate_config(base_config(name="My_Worker"))
    assert any("name" in e for e in errors)


def test_bad_entry_extension_rejected():
    _, errors = validate_config(base_config(main="src/index.py"))
    assert any("main" in e for e in errors)


def test_bad_compatibility_date_rejected():
    _, errors = validate_config(base_config(compatibility_date="2026-13-01"))
    assert any("compatibility_date" in e for e in errors)
    _, errors = validate_config(base_config(compatibility_date="Nov 30 2026"))
    assert any("compatibility_date" in e for e in errors)


def test_route_must_start_with_slash():
    _, errors = validate_config(base_config(routes=[{"pattern": "health"}]))
    assert any("must start with '/'" in e for e in errors)


def test_duplicate_route_rejected():
    _, errors = validate_config(base_config(routes=[
        {"pattern": "/a"}, {"pattern": "/a"}]))
    assert any("duplicate" in e for e in errors)


def test_duplicate_binding_across_groups_rejected():
    _, errors = validate_config(base_config(
        kv_namespaces=[{"binding": "SHARED"}],
        queues=[{"binding": "SHARED"}]))
    assert any("used more than once" in e for e in errors)


def test_cpu_limit_rejected():
    _, errors = validate_config(base_config(cpu_ms=99_999))
    assert any("cpu_ms" in e for e in errors)


def test_non_dict_config_rejected():
    config, errors = validate_config("not a dict")
    assert config is None and errors
