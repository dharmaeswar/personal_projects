"""Tests for the compiler-backend validation pass."""
from dataplane.compiler import Budget, Program, build_pipeline_tables, validate


def test_valid_program_passes():
    result = validate(Program(name="edge-router"))
    assert result.ok
    assert result.violations == []


def test_table_capacity_over_budget_rejected():
    result = validate(Program(name="big", mac_capacity=4096))
    assert not result.ok
    assert any("MAC table capacity 4096" in v for v in result.violations)


def test_usage_over_capacity_rejected():
    result = validate(Program(name="edge", mac_capacity=2), mac_used=3)
    assert not result.ok
    assert any("MAC table holds 3 entries" in v for v in result.violations)


def test_too_many_stages_rejected():
    result = validate(Program(name="deep", stages=[f"s{i}" for i in range(13)]))
    assert not result.ok
    assert any("13 stages exceeds budget" in v for v in result.violations)


def test_duplicate_stage_rejected():
    result = validate(Program(name="dup", stages=["parse", "l2", "l2", "egress"]))
    assert not result.ok
    assert any("duplicate stage: l2" in v for v in result.violations)


def test_unbound_header_rejected():
    result = validate(Program(name="weird", headers=["ethernet", "ipv4", "mpls"]))
    assert not result.ok
    assert any("unbound header: mpls" in v for v in result.violations)


def test_all_violations_listed_together():
    result = validate(Program(name="bad", mac_capacity=9999, acl_capacity=999,
                              stages=["parse", "parse"]))
    assert len(result.violations) >= 3


def test_build_pipeline_tables_uses_program_sizes():
    mac, lpm, acl = build_pipeline_tables(
        Program(name="small", mac_capacity=8, lpm_capacity=4, acl_capacity=2))
    assert (mac.capacity, lpm.capacity, acl.capacity) == (8, 4, 2)
    assert isinstance(validate(Program(name="small"), Budget()), object)
