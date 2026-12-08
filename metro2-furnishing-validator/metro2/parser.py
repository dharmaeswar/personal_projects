"""Metro 2 base-segment parser.

Field offsets follow the Credit Reporting Resource Guide (CRRG) base
segment layout: a fixed-width 426-character record. Only the fields the
validator reasons about are parsed; the rest of the record is carried
as filler so round-tripping a built record keeps its length.

All data is synthetic and seeded. No real furnisher, consumer, or
account data is used, and nothing here is a claim about any real
institution.
"""

RECORD_LENGTH = 426
RECORD_DESCRIPTOR_WORD = "0426"

# (name, start, end) — 1-indexed, end-exclusive in Python slice terms.
FIELDS = [
    ("record_descriptor_word", 1, 5),
    ("processing_indicator", 5, 6),
    ("time_stamp", 6, 20),
    ("correction_indicator", 20, 21),
    ("identification_number", 21, 41),
    ("cycle_identifier", 41, 43),
    ("consumer_account_number", 43, 63),
    ("portfolio_type", 63, 64),
    ("account_type", 64, 66),
    ("date_opened", 66, 74),
    ("credit_limit", 74, 83),
    ("highest_credit", 83, 92),
    ("terms_duration", 92, 95),
    ("terms_frequency", 95, 96),
    ("scheduled_monthly_payment", 96, 105),
    ("actual_payment_amount", 105, 114),
    ("account_status", 114, 116),
    ("payment_rating", 116, 118),
    ("payment_history_profile", 118, 142),
    ("special_comment_code", 142, 144),
    ("compliance_condition_code", 144, 146),
    ("current_balance", 146, 155),
    ("amount_past_due", 155, 164),
    ("original_chargeoff_amount", 164, 173),
    ("date_of_account_information", 173, 181),
    ("date_of_first_delinquency", 181, 189),
    ("date_closed", 189, 197),
    ("date_of_last_payment", 197, 205),
    ("interest_type_indicator", 205, 206),
    ("surname", 206, 231),
    ("first_name", 231, 251),
    ("middle_name", 251, 271),
    ("generation_code", 271, 272),
    ("social_security_number", 272, 281),
    ("date_of_birth", 281, 289),
    ("telephone_number", 289, 299),
    ("ecoa_code", 299, 300),
    ("consumer_information_indicator", 300, 302),
    ("country_code", 302, 304),
    ("address_1", 304, 336),
    ("address_2", 336, 368),
    ("city", 368, 388),
    ("state", 388, 390),
    ("postal_code", 390, 399),
    ("address_indicator", 399, 400),
    ("residence_code", 400, 401),
]

FIELD_MAP = {name: (start - 1, end - 1) for name, start, end in FIELDS}


class ParseError(ValueError):
    """Raised when a line is not a parseable Metro 2 base segment."""


def parse_record(line):
    """Parse one 426-character Metro 2 base-segment line into a dict."""
    if len(line) != RECORD_LENGTH:
        raise ParseError(
            f"record length {len(line)} != {RECORD_LENGTH}")
    if line[0:4] != RECORD_DESCRIPTOR_WORD:
        raise ParseError(
            f"record descriptor word {line[0:4]!r} != "
            f"{RECORD_DESCRIPTOR_WORD!r}")
    record = {}
    for name, (start, end) in FIELD_MAP.items():
        record[name] = line[start:end]
    return record


def parse_file(text):
    """Parse a Metro 2 file (one record per line) into a list of dicts.

    Blank lines are skipped. Lines that fail to parse are returned in
    the errors list instead of raising, so one bad record never hides
    the rest of the file.
    """
    records, errors = [], []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(parse_record(line.rstrip("\n")))
        except ParseError as exc:
            errors.append({"line": lineno, "error": str(exc),
                           "raw": line[:80]})
    return records, errors


def amount(field):
    """Metro 2 money fields are 9-digit zero-padded whole dollars."""
    field = field.strip()
    if not field:
        return 0
    return int(field)


def parse_date(field):
    """MMDDYYYY date field; returns (year, month, day) or None."""
    field = field.strip()
    if len(field) != 8 or not field.isdigit():
        return None
    month, day, year = int(field[0:2]), int(field[2:4]), int(field[4:8])
    if not (1 <= month <= 12 and 1 <= day <= 31 and 1900 <= year <= 2100):
        return None
    return (year, month, day)


def build_record(**values):
    """Build a 426-character base segment from field values.

    Unspecified fields default to blanks, except the descriptor word
    (0426), processing indicator (1) and cycle identifier (01).
    """
    chars = [" "] * RECORD_LENGTH
    defaults = {
        "record_descriptor_word": RECORD_DESCRIPTOR_WORD,
        "processing_indicator": "1",
        "cycle_identifier": "01",
    }
    merged = {**defaults, **values}
    for name, value in merged.items():
        if name not in FIELD_MAP:
            raise KeyError(f"unknown Metro 2 field: {name}")
        start, end = FIELD_MAP[name]
        width = end - start
        text = str(value)
        if len(text) > width:
            raise ValueError(f"{name} value {text!r} exceeds width {width}")
        chars[start:end] = list(text.ljust(width))
    return "".join(chars)
