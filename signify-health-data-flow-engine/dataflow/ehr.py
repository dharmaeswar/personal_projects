"""Electronic Health Record interface.

Normalizes encounter, vital, and lab records from heterogeneous
feeds into one canonical record. This is a demo-scale mapping over
synthetic data — it is not a real FHIR/HL7 integration and makes no
claim about any real EHR system.
"""

CANONICAL_FIELDS = ("patient_id", "record_type", "recorded_at", "code", "value", "unit")

_UNIT_CONVERSIONS = {
    ("F", "C"): lambda v: round((v - 32) * 5 / 9, 1),
    ("mg/dL", "mg/dL"): lambda v: v,
    ("mmHg", "mmHg"): lambda v: v,
    ("bpm", "bpm"): lambda v: v,
}

_LAB_ALIASES = {"HGB": "hemoglobin", "A1C": "hba1c", "LDL": "ldl_cholesterol"}


class EhrError(Exception):
    pass


def normalize(record):
    """Map one raw EHR feed record to the canonical schema.

    Accepts encounter, vital, and lab shapes. Raises EhrError on a
    missing patient id, unknown record type, or unconvertible unit.
    """
    patient_id = record.get("patient_id") or record.get("patient")
    if not patient_id:
        raise EhrError("missing patient_id")
    record_type = (record.get("record_type") or record.get("type") or "").lower()
    if record_type not in ("encounter", "vital", "lab"):
        raise EhrError(f"unknown record_type: {record_type!r}")
    code = record.get("code") or record.get("test") or record.get("measure")
    if not code:
        raise EhrError("missing code/test/measure")
    if record_type == "lab":
        code = _LAB_ALIASES.get(str(code).upper(), str(code).lower())
    raw_unit = record.get("unit") or ""
    target_unit = "C" if record_type == "vital" and str(code).lower() in ("temperature", "temp") else raw_unit
    value = record.get("value")
    if value is None:
        raise EhrError("missing value")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise EhrError(f"non-numeric value: {value!r}") from None
    converter = _UNIT_CONVERSIONS.get((raw_unit, target_unit))
    if converter is None and raw_unit != target_unit:
        raise EhrError(f"no conversion {raw_unit!r} -> {target_unit!r}")
    if converter is not None:
        value = converter(value)
    return {
        "patient_id": str(patient_id),
        "record_type": record_type,
        "recorded_at": record.get("recorded_at") or record.get("timestamp") or "",
        "code": str(code).lower(),
        "value": value,
        "unit": target_unit,
    }


def summarize_by_patient(records):
    """Count canonical records per patient, by record type."""
    summary = {}
    for record in records:
        per_patient = summary.setdefault(record["patient_id"], {})
        per_patient[record["record_type"]] = per_patient.get(record["record_type"], 0) + 1
    return summary
