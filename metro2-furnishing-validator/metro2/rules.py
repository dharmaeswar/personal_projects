"""Metro 2 furnishing validator: pre-submission validation rules.

Each rule mirrors a furnisher duty in the JD and in FCRA / Regulation V
accuracy-and-integrity practice: format checks, cross-field checks,
logical-progression checks and month-over-month checks that catch a
defect before the file is transmitted to the bureaus.
"""

from .parser import amount, parse_date

ACCOUNT_STATUSES = {
    "11", "13", "61", "62", "63", "64", "65", "71", "78", "80", "82",
    "83", "84", "88", "89", "93", "94", "95", "97", "DA", "DF",
}
# Statuses that report a delinquency and therefore require a date of
# first delinquency.
DEROGATORY_STATUSES = {"71", "78", "80", "82", "83", "84", "93", "94",
                       "95", "97"}
CURRENT_STATUSES = {"11", "13"}
PAYMENT_RATINGS = set("0123456789") | {"G", "L"}
PROFILE_CHARS = set("0123456789BDEGKL*")
PORTFOLIO_TYPES = {"I", "R", "M", "C", "O"}
SPECIAL_COMMENT_CODES = {
    "", "  ", "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K",
    "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X",
    "Y", "Z", "AA", "AB", "AC", "AD", "AE", "AF", "AG", "AH", "AI",
    "AJ", "AK", "AL", "AM", "AN", "AO", "AP", "AQ", "AR", "AS", "AT",
    "AU", "AV", "AW", "AX", "AY", "AZ", "BA", "BB", "BC", "BD", "BE",
    "BF", "BG", "BH", "BI", "BJ", "BK", "BL", "BM", "BN", "BO", "BP",
}
COMPLIANCE_CONDITION_CODES = {
    "", "  ", "XA", "XB", "XC", "XD", "XE", "XF", "XG", "XH", "XI",
    "XJ", "XK", "XL", "XM", "XN", "XO", "XP", "XQ", "XR", "XS", "XT",
    "XU", "XV", "XW", "XX", "XY", "XZ", "YA", "YB", "YC", "YD", "YE",
    "YF", "YG", "YH", "YI", "YJ", "YK", "YL", "YM", "YN", "YO", "YP",
    "YQ", "YR", "YS", "YT", "YU", "YV", "YW", "YX", "YY", "YZ", "ZA",
    "ZB", "ZC", "ZD", "ZE", "ZF", "ZG", "ZH", "ZI", "ZJ", "ZK", "ZL",
    "ZM", "ZN", "ZO", "ZP", "ZQ", "ZR", "ZS", "ZT", "ZU", "ZV", "ZW",
    "ZX", "ZY", "ZZ",
}

# A balance move of more than half in one month is flagged for review:
# it is usually a servicing-feed or mapping defect, not a real change.
BALANCE_JUMP_THRESHOLD = 0.50


def _result(rule, account, passed, detail):
    return {"rule": rule, "account": account, "passed": passed,
            "detail": detail}


def validate_record(record):
    """Run every single-record rule over one parsed Metro 2 record."""
    acct = record["consumer_account_number"].strip()
    results = []

    status = record["account_status"].strip()
    results.append(_result(
        "R03 account status is a valid Metro 2 code", acct,
        status in ACCOUNT_STATUSES,
        f"account status {status!r}"))

    rating = record["payment_rating"].strip()
    results.append(_result(
        "R04 payment rating is a valid Metro 2 code", acct,
        rating in PAYMENT_RATINGS,
        f"payment rating {rating!r}"))

    profile = record["payment_history_profile"]
    bad_chars = sorted(set(profile) - PROFILE_CHARS)
    results.append(_result(
        "R05 payment history profile is 24 valid characters", acct,
        len(profile) == 24 and not bad_chars,
        f"profile {profile!r}" + (f"; bad chars {bad_chars}" if bad_chars
                                   else "")))

    portfolio = record["portfolio_type"].strip()
    results.append(_result(
        "R13 portfolio type is a valid Metro 2 code", acct,
        portfolio in PORTFOLIO_TYPES,
        f"portfolio type {portfolio!r}"))

    # Cross-field: a derogatory status must carry a date of first
    # delinquency, and it must be a real calendar date.
    dofd = parse_date(record["date_of_first_delinquency"])
    results.append(_result(
        "R06 derogatory status carries a date of first delinquency",
        acct,
        status not in DEROGATORY_STATUSES or dofd is not None,
        f"status {status}, DOFD "
        f"{record['date_of_first_delinquency'].strip()!r}"))

    balance = amount(record["current_balance"])
    past_due = amount(record["amount_past_due"])
    results.append(_result(
        "R07 amount past due cannot exceed current balance", acct,
        past_due <= balance,
        f"balance ${balance:,}, past due ${past_due:,}"))

    results.append(_result(
        "R08 current/paid account carries no amount past due", acct,
        status not in CURRENT_STATUSES or past_due == 0,
        f"status {status}, past due ${past_due:,}"))

    info_date = parse_date(record["date_of_account_information"])
    results.append(_result(
        "R09 date of first delinquency is on/before the information date",
        acct,
        dofd is None or info_date is None or dofd <= info_date,
        f"DOFD {record['date_of_first_delinquency'].strip()!r}, "
        f"info date {record['date_of_account_information'].strip()!r}"))

    comment = record["special_comment_code"].strip()
    results.append(_result(
        "R10a special comment code is a valid Metro 2 code", acct,
        comment in SPECIAL_COMMENT_CODES,
        f"special comment code {comment!r}"))

    condition = record["compliance_condition_code"].strip()
    results.append(_result(
        "R10b compliance condition code is a valid Metro 2 code", acct,
        condition in COMPLIANCE_CONDITION_CODES,
        f"compliance condition code {condition!r}"))

    opened = parse_date(record["date_opened"])
    last_payment = parse_date(record["date_of_last_payment"])
    results.append(_result(
        "R11 dates are ordered: opened and last payment on/before info date",
        acct,
        (opened is None or info_date is None or opened <= info_date)
        and (last_payment is None or info_date is None
             or last_payment <= info_date),
        f"opened {record['date_opened'].strip()!r}, last payment "
        f"{record['date_of_last_payment'].strip()!r}, info date "
        f"{record['date_of_account_information'].strip()!r}"))

    return results


def validate_month_over_month(current, prior):
    """Month-over-month checks between this month's and last month's
    record for the same account number."""
    acct = current["consumer_account_number"].strip()
    results = []
    cur_balance = amount(current["current_balance"])
    prior_balance = amount(prior["current_balance"])
    if prior_balance > 0:
        change = abs(cur_balance - prior_balance) / prior_balance
        results.append(_result(
            "R12a balance moved no more than 50% month over month",
            acct, change <= BALANCE_JUMP_THRESHOLD,
            f"balance ${prior_balance:,} -> ${cur_balance:,} "
            f"({change:.0%} change)"))
    cur_status = current["account_status"].strip()
    prior_status = prior["account_status"].strip()
    results.append(_result(
        "R12b derogatory status did not clear to current without a "
        "DOFD change", acct,
        not (prior_status in DEROGATORY_STATUSES
             and cur_status in CURRENT_STATUSES
             and current["date_of_first_delinquency"]
             == prior["date_of_first_delinquency"]),
        f"status {prior_status} -> {cur_status}"))
    cur_profile = current["payment_history_profile"]
    prior_profile = prior["payment_history_profile"]
    results.append(_result(
        "R12c payment history profile shifted by exactly one month",
        acct, cur_profile[1:] == prior_profile[:-1],
        f"prior {prior_profile!r}, current {cur_profile!r}"))
    return results


def run_all(records, prior_records=None):
    """Validate every record, plus month-over-month checks where a
    prior-month record exists for the same account."""
    results = []
    for record in records:
        results.extend(validate_record(record))
    if prior_records:
        prior_by_acct = {r["consumer_account_number"].strip(): r
                         for r in prior_records}
        for record in records:
            prior = prior_by_acct.get(
                record["consumer_account_number"].strip())
            if prior is not None:
                results.extend(
                    validate_month_over_month(record, prior))
    return results
