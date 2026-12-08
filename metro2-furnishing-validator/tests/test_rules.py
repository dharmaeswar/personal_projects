from metro2.data import build_dataset
from metro2.parser import build_record, parse_file, parse_record
from metro2.rules import run_all, validate_month_over_month, validate_record


def test_parse_record_length_and_fields():
    line = build_record(
        consumer_account_number="PL-1001",
        portfolio_type="I",
        account_status="11",
        payment_rating="0",
        payment_history_profile="0" * 24,
        current_balance="000008500",
        amount_past_due="000000000",
        date_of_account_information="12012026",
    )
    assert len(line) == 426
    record = parse_record(line)
    assert record["consumer_account_number"].strip() == "PL-1001"
    assert record["account_status"].strip() == "11"
    assert record["current_balance"] == "000008500"


def test_parse_rejects_short_record():
    import pytest
    with pytest.raises(ValueError):
        parse_record("0426" + " " * 100)


def test_parse_file_collects_errors_without_losing_good_records():
    good = build_record(consumer_account_number="PL-1001")
    bad = "short line"
    records, errors = parse_file(good + "\n" + bad + "\n")
    assert len(records) == 1
    assert len(errors) == 1
    assert errors[0]["line"] == 2


def test_clean_record_passes_all_single_record_rules():
    line = build_record(
        consumer_account_number="PL-1001",
        portfolio_type="I",
        account_status="11",
        payment_rating="0",
        payment_history_profile="0" * 24,
        current_balance="000008500",
        amount_past_due="000000000",
        date_of_account_information="12012026",
    )
    results = validate_record(parse_record(line))
    assert all(r["passed"] for r in results)


def test_derogatory_status_without_dofd_fails():
    line = build_record(
        consumer_account_number="PL-1003",
        account_status="71",
        date_of_first_delinquency="",
        date_of_account_information="12012026",
    )
    failed = [r for r in validate_record(parse_record(line))
              if not r["passed"]]
    assert any("R06" in r["rule"] for r in failed)


def test_past_due_above_balance_fails():
    line = build_record(
        consumer_account_number="SL-2002",
        account_status="71",
        current_balance="000000500",
        amount_past_due="000000900",
        date_of_first_delinquency="10012026",
        date_of_account_information="12012026",
    )
    failed = [r for r in validate_record(parse_record(line))
              if not r["passed"]]
    assert any("R07" in r["rule"] for r in failed)


def test_current_account_with_past_due_fails():
    line = build_record(
        consumer_account_number="HL-3001",
        account_status="11",
        current_balance="000185000",
        amount_past_due="000000200",
        date_of_account_information="12012026",
    )
    failed = [r for r in validate_record(parse_record(line))
              if not r["passed"]]
    assert any("R08" in r["rule"] for r in failed)


def test_dofd_after_information_date_fails():
    line = build_record(
        consumer_account_number="HL-3002",
        account_status="71",
        date_of_first_delinquency="12022026",
        date_of_account_information="12012026",
    )
    failed = [r for r in validate_record(parse_record(line))
              if not r["passed"]]
    assert any("R09" in r["rule"] for r in failed)


def test_bad_profile_character_fails():
    line = build_record(
        consumer_account_number="CC-4002",
        payment_history_profile="Z" + "0" * 23,
    )
    failed = [r for r in validate_record(parse_record(line))
              if not r["passed"]]
    assert any("R05" in r["rule"] for r in failed)


def test_month_over_month_balance_jump_fails():
    from metro2.parser import parse_record
    current = parse_record(build_record(
        consumer_account_number="CC-4003",
        account_status="11",
        current_balance="000002400",
        payment_history_profile="0" * 24,
        date_of_account_information="12012026"))
    prior = parse_record(build_record(
        consumer_account_number="CC-4003",
        account_status="11",
        current_balance="000001000",
        payment_history_profile="0" * 24,
        date_of_account_information="11012026"))
    failed = [r for r in validate_month_over_month(current, prior)
              if not r["passed"]]
    assert len(failed) == 1
    assert "R12a" in failed[0]["rule"]


def test_status_clearing_without_dofd_change_fails():
    from metro2.parser import parse_record
    current = parse_record(build_record(
        consumer_account_number="PL-1005",
        account_status="11",
        date_of_first_delinquency="10012026",
        payment_history_profile="0" * 24,
        date_of_account_information="12012026"))
    prior = parse_record(build_record(
        consumer_account_number="PL-1005",
        account_status="71",
        date_of_first_delinquency="10012026",
        payment_history_profile="0" * 24,
        date_of_account_information="11012026"))
    failed = [r for r in validate_month_over_month(current, prior)
              if not r["passed"]]
    assert any("R12b" in r["rule"] for r in failed)


def test_profile_shift_by_one_month_passes():
    from metro2.parser import parse_record
    current = parse_record(build_record(
        consumer_account_number="PL-1002",
        account_status="71",
        payment_history_profile="1" + "0" * 23,
        date_of_account_information="12012026"))
    prior = parse_record(build_record(
        consumer_account_number="PL-1002",
        account_status="71",
        payment_history_profile="0" * 24,
        date_of_account_information="11012026"))
    assert all(r["passed"]
               for r in validate_month_over_month(current, prior))


def test_seeded_dataset_defect_counts():
    furnished_text, prior_text, servicing, disputes = build_dataset()
    records, errors = parse_file(furnished_text)
    prior_records, _ = parse_file(prior_text)
    assert not errors
    assert len(records) == 12
    results = run_all(records, prior_records)
    failed = [r for r in results if not r["passed"]]
    assert len(results) == 168
    assert len(failed) == 7
    rules = sorted(r["rule"][:3] for r in failed)
    assert rules == ["R05", "R06", "R07", "R08", "R09", "R12", "R12"]
