"""Source-to-target mapping specifications and their execution.

A mapping spec is the durable contract between a source system and the
data product built from it: one row per target field naming the source
field, the transformation rule, the default applied when the source is
null, and what happens when a row cannot be mapped (exception handling).
The same spec both documents the build and executes it, so the document
and the code cannot drift apart. A reconciliation step then proves the
execution accounted for every source row: mapped + exceptions = source.
"""

from dataclasses import dataclass, field

# Exception actions a mapping rule can declare.
REJECT = "reject"          # row goes to the exception list with a reason
DEFAULT = "default"        # the declared default value is used instead
PASS_NULL = "pass_null"    # null is acceptable; the target stays null


@dataclass
class FieldMapping:
    source_field: str
    target_field: str
    transform: str = "direct"        # direct | upper | value_map
    value_map: dict = field(default_factory=dict)
    default: object = None
    on_missing: str = PASS_NULL      # behaviour when the source value is null
    rule: str = ""                   # plain-language statement of the rule


# The mapping spec for loans -> portfolio mart, written the way an
# enterprise data analyst would hand it to a developer or tester.
LOAN_MAPPINGS = [
    FieldMapping("loan_id", "portfolio_loan_key", transform="direct",
                 on_missing=REJECT,
                 rule="Loan identifier is the portfolio key; a loan with no "
                      "identifier cannot be loaded and is rejected."),
    FieldMapping("segment", "portfolio_segment", transform="upper",
                 on_missing=DEFAULT, default="UNMAPPED",
                 rule="Segment is upper-cased to the mart's code style; a "
                      "missing segment loads as UNMAPPED for follow-up."),
    FieldMapping("outstanding", "outstanding_usd", transform="direct",
                 on_missing=DEFAULT, default=0.0,
                 rule="Outstanding balance carries over unchanged; a missing "
                      "balance loads as 0.0 and is flagged by quality checks."),
    FieldMapping("risk_rating", "credit_risk_rating", transform="direct",
                 on_missing=REJECT,
                 rule="A loan with no risk rating cannot be reported by "
                      "rating, so the row is rejected to the exception list."),
    FieldMapping("status", "loan_status", transform="value_map",
                 value_map={"Active": "OPEN", "Watch": "OPEN_WATCH",
                            "Closed": "CLOSED"},
                 on_missing=DEFAULT, default="UNKNOWN",
                 rule="Source statuses map to the mart's three reporting "
                      "statuses; unmapped values are rejected."),
]


def _apply_transform(mapping, value):
    if mapping.transform == "direct":
        return value
    if mapping.transform == "upper":
        return str(value).upper()
    if mapping.transform == "value_map":
        if value not in mapping.value_map:
            raise ValueError(f"no target value mapped for {value!r}")
        return mapping.value_map[value]
    raise ValueError(f"unknown transform {mapping.transform!r}")


def apply_mappings(rows, mappings):
    """Execute a mapping spec over source rows.

    Returns (mapped_rows, exceptions). Every source row lands in exactly
    one of the two lists; an exception carries the source row, the field
    that failed and the reason, ready for defect triage.
    """
    mapped, exceptions = [], []
    for row in rows:
        target, failure = {}, None
        for m in mappings:
            value = row.get(m.source_field)
            if value is None:
                if m.on_missing == REJECT:
                    failure = (m.source_field,
                               f"{m.source_field} is null and the mapping "
                               f"rule rejects the row")
                    break
                if m.on_missing == DEFAULT:
                    target[m.target_field] = m.default
                    continue
                target[m.target_field] = None
                continue
            try:
                target[m.target_field] = _apply_transform(m, value)
            except ValueError as exc:
                failure = (m.source_field, str(exc))
                break
        if failure:
            exceptions.append({"row": row, "field": failure[0],
                               "reason": failure[1]})
        else:
            mapped.append(target)
    return mapped, exceptions


def reconcile(source_rows, mapped_rows, exceptions,
              source_amount_field=None, target_amount_field=None):
    """Reconciliation checks over a mapping run.

    Row-count balance must hold exactly; when amount fields are named,
    the mapped total must equal the source total over the mapped rows
    (within 0.01) so no value is silently dropped or duplicated.
    """
    result = {
        "source_rows": len(source_rows),
        "mapped_rows": len(mapped_rows),
        "exception_rows": len(exceptions),
        "counts_balance": len(mapped_rows) + len(exceptions) == len(source_rows),
    }
    if source_amount_field and target_amount_field:
        rejected_ids = {id(e["row"]) for e in exceptions}
        source_total = sum(r[source_amount_field] for r in source_rows
                           if id(r) not in rejected_ids
                           and r.get(source_amount_field) is not None)
        mapped_total = sum(r[target_amount_field] for r in mapped_rows
                           if r.get(target_amount_field) is not None)
        result["source_amount"] = round(source_total, 2)
        result["mapped_amount"] = round(mapped_total, 2)
        result["amounts_balance"] = abs(source_total - mapped_total) <= 0.01
    return result
