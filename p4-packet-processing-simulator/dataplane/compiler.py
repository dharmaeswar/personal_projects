"""Compiler-backend validation pass: check a data-plane program fits
the hardware budget before it is loaded.

Models the resource-management work the role describes: table sizes
against entry budgets, pipeline stages against the stage budget,
action conflicts between tables, and unbound headers the parser never
extracts. A program that fails validation is rejected with every
violation listed, not loaded and debugged later.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .tables import AclTable, LpmTable, MacTable


@dataclass
class Program:
    """A declarative description of one data-plane program."""

    name: str
    mac_capacity: int = 1024
    lpm_capacity: int = 512
    acl_capacity: int = 256
    stages: list[str] = field(default_factory=lambda: ["parse", "l2", "l3", "acl", "egress"])
    headers: list[str] = field(default_factory=lambda: ["ethernet", "ipv4", "tcp", "udp"])
    actions: list[str] = field(default_factory=list)


@dataclass
class Budget:
    max_mac_entries: int = 1024
    max_lpm_entries: int = 512
    max_acl_rules: int = 256
    max_stages: int = 12
    known_headers: tuple[str, ...] = ("ethernet", "ipv4", "tcp", "udp", "ipv6")


@dataclass
class ValidationResult:
    ok: bool
    violations: list[str]

    def __str__(self) -> str:
        if self.ok:
            return "validation passed"
        return "validation failed: " + "; ".join(self.violations)


def validate(program: Program, budget: Budget | None = None,
             mac_used: int = 0, lpm_used: int = 0, acl_used: int = 0) -> ValidationResult:
    """Validate a program against the budget and its own consistency."""
    budget = budget or Budget()
    violations: list[str] = []
    if program.mac_capacity > budget.max_mac_entries:
        violations.append(
            f"MAC table capacity {program.mac_capacity} exceeds budget "
            f"{budget.max_mac_entries}")
    if program.lpm_capacity > budget.max_lpm_entries:
        violations.append(
            f"LPM table capacity {program.lpm_capacity} exceeds budget "
            f"{budget.max_lpm_entries}")
    if program.acl_capacity > budget.max_acl_rules:
        violations.append(
            f"ACL capacity {program.acl_capacity} exceeds budget {budget.max_acl_rules}")
    if mac_used > program.mac_capacity:
        violations.append(
            f"MAC table holds {mac_used} entries, capacity {program.mac_capacity}")
    if lpm_used > program.lpm_capacity:
        violations.append(
            f"LPM table holds {lpm_used} entries, capacity {program.lpm_capacity}")
    if acl_used > program.acl_capacity:
        violations.append(
            f"ACL holds {acl_used} rules, capacity {program.acl_capacity}")
    if len(program.stages) > budget.max_stages:
        violations.append(
            f"{len(program.stages)} stages exceeds budget {budget.max_stages}")
    seen: set[str] = set()
    for stage in program.stages:
        if stage in seen:
            violations.append(f"duplicate stage: {stage}")
        seen.add(stage)
    for header in program.headers:
        if header not in budget.known_headers:
            violations.append(f"unbound header: {header} (parser never extracts it)")
    # Duplicate action names in one program are a naming conflict.
    if len(program.actions) != len(set(program.actions)):
        violations.append("duplicate action names in program")
    return ValidationResult(ok=not violations, violations=violations)


def build_pipeline_tables(program: Program) -> tuple[MacTable, LpmTable, AclTable]:
    """Create the three tables sized by the validated program."""
    return (MacTable(capacity=program.mac_capacity),
            LpmTable(capacity=program.lpm_capacity),
            AclTable(capacity=program.acl_capacity))
