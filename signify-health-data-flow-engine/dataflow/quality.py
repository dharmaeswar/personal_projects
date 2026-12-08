"""Data-quality rules with quarantine.

Every rule names itself; a failing record is quarantined with the
rule that caught it. Nothing invalid reaches the store.
"""

RULES = (
    "patient_id_present",
    "recorded_at_present",
    "value_in_range",
    "no_duplicate_record_id",
    "code_known",
)


def check_record(record, seen_ids, known_codes):
    """Return a list of rule names the record violates (empty = valid)."""
    failures = []
    if not record.get("patient_id"):
        failures.append("patient_id_present")
    if not record.get("recorded_at"):
        failures.append("recorded_at_present")
    value = record.get("value")
    if value is None:
        failures.append("value_in_range")
    else:
        try:
            value = float(value)
        except (TypeError, ValueError):
            failures.append("value_in_range")
        else:
            if record.get("record_type") == "vital" and str(record.get("code")).lower() in ("temperature", "temp"):
                # Range-check in Celsius; convert Fahrenheit first.
                celsius = (value - 32) * 5 / 9 if str(record.get("unit")).upper() == "F" else value
                if not (30.0 <= celsius <= 45.0):
                    failures.append("value_in_range")
            elif not (-1_000_000 <= value <= 1_000_000):
                failures.append("value_in_range")
    record_id = record.get("record_id") or record.get("id")
    if record_id is not None:
        if record_id in seen_ids:
            failures.append("no_duplicate_record_id")
        else:
            seen_ids.add(record_id)
    code = str(record.get("code") or "").lower()
    code = {"hgb": "hemoglobin", "a1c": "hba1c", "ldl": "ldl_cholesterol"}.get(code, code)
    if code and code not in known_codes:
        failures.append("code_known")
    return failures


def validate(records, known_codes):
    """Split records into (valid, quarantined) with rule names attached."""
    seen_ids = set()
    valid, quarantined = [], []
    for record in records:
        failures = check_record(record, seen_ids, known_codes)
        if failures:
            quarantined.append({"record": record, "failed_rules": failures})
        else:
            valid.append(record)
    return valid, quarantined
