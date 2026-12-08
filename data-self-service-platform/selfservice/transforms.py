"""Transformation rules: concat, pivot, conditional logic, multi-file joins."""

from __future__ import annotations

import re
from typing import Any

from .models import TransformRule


def _coerce(value: str) -> Any:
    if value == "":
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def apply_concat(rule: TransformRule, row: dict[str, str], sep: str = " ") -> str:
    return sep.join(str(row.get(f, "")) for f in rule.inputs).strip()


def apply_pivot(
    rows: list[dict[str, str]], index_field: str, pivot_field: str, value_field: str
) -> list[dict[str, str]]:
    """Long -> wide: one row per index value, one column per pivot value."""
    pivots = sorted({r[pivot_field] for r in rows if r.get(pivot_field)})
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        key = r.get(index_field, "")
        out.setdefault(key, {index_field: key})
        if r.get(pivot_field):
            out[key][f"{value_field}_{r[pivot_field]}"] = r.get(value_field, "")
    return [out[k] for k in sorted(out)]


_COND_RE = re.compile(r"^(\w+)\s*(==|!=|>=|<=|>|<)\s*(.+)$")


def _eval_condition(condition: str, row: dict[str, str]) -> bool:
    m = _COND_RE.match(condition.strip())
    if not m:
        raise ValueError(f"unsupported condition: {condition!r}")
    field, op, raw = m.groups()
    left = _coerce(row.get(field, ""))
    right = _coerce(raw.strip().strip("'\""))
    if left is None or right is None:
        return False
    return {"==": left == right, "!=": left != right, ">=": left >= right,
            "<=": left <= right, ">": left > right, "<": left < right}[op]


def apply_conditional(rule: TransformRule, row: dict[str, str]) -> str:
    """expression format: '<value-if-true> | <value-if-false>' with rule.condition."""
    if rule.condition is None:
        raise ValueError("conditional rule needs a condition")
    true_val, _, false_val = rule.expression.partition("|")
    return (true_val if _eval_condition(rule.condition, row) else false_val).strip()


def apply_join(
    left: list[dict[str, str]], right: list[dict[str, str]],
    left_key: str, right_key: str,
) -> list[dict[str, str]]:
    """Left join on a key; right-side columns are prefixed when they collide."""
    index: dict[str, dict[str, str]] = {}
    for r in right:
        index.setdefault(r.get(right_key, ""), r)
    out = []
    for row in left:
        merged = dict(row)
        match = index.get(row.get(left_key, ""))
        if match:
            for k, v in match.items():
                if k == right_key:
                    continue
                merged[k if k not in merged else f"right_{k}"] = v
        out.append(merged)
    return out


def apply_rule(rule: TransformRule, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    if rule.kind == "concat":
        return [{**r, rule.output_field: apply_concat(rule, r)} for r in rows]
    if rule.kind == "conditional":
        return [{**r, rule.output_field: apply_conditional(rule, r)} for r in rows]
    if rule.kind == "pivot":
        if len(rule.inputs) != 3:
            raise ValueError("pivot rule needs inputs [index, pivot, value]")
        return apply_pivot(rows, rule.inputs[0], rule.inputs[1], rule.inputs[2])
    if rule.kind == "join":
        raise ValueError("join needs a second dataset; use apply_join directly")
    raise ValueError(f"unknown transform kind: {rule.kind!r}")
