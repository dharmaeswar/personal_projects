"""Seeded synthetic data for the Metro 2 furnishing validator.

Twelve synthetic accounts across personal loans, student loans, home
loans and credit cards. A few defects are planted on purpose — a
derogatory status with no date of first delinquency, an amount past due
larger than the balance, a current account carrying a past-due amount,
a bad payment-history character, a month-over-month balance jump, a
status that cleared without a DOFD change, and two reconciliation
variances — so the validator has real defects to catch and the report
honestly shows them instead of hiding them.

All data is synthetic and seeded. No real furnisher, consumer, or
account data is used.
"""

from datetime import date

from .disputes import close_dispute, new_dispute
from .parser import build_record

INFO_DATE = "12012026"
FURNISHER_ID = "SOFI0001"


def _money(dollars):
    return f"{dollars:09d}"


def _record(acct, product, status, rating, profile, balance, past_due,
            dofd="", opened="01012024", last_payment="11012026",
            account_type="00", credit_limit=0, highest_credit=0):
    return build_record(
        time_stamp="12012026000000",
        identification_number=FURNISHER_ID,
        consumer_account_number=acct,
        portfolio_type=product,
        account_type=account_type,
        date_opened=opened,
        credit_limit=_money(credit_limit),
        highest_credit=_money(highest_credit),
        terms_duration="036",
        terms_frequency="M",
        scheduled_monthly_payment=_money(450),
        actual_payment_amount=_money(450),
        account_status=status,
        payment_rating=rating,
        payment_history_profile=profile,
        current_balance=_money(balance),
        amount_past_due=_money(past_due),
        date_of_account_information=INFO_DATE,
        date_of_first_delinquency=dofd,
        date_of_last_payment=last_payment,
        surname="TEST",
        first_name="CASE",
        social_security_number="123456789",
        date_of_birth="01011990",
        ecoa_code="1",
        consumer_information_indicator="  ",
        country_code="US",
        city="FRISCO",
        state="TX",
        postal_code="75034",
    )


def _prior(record, balance=None, status=None, profile=None):
    """Rebuild a record as it looked last month: same account, profile
    shifted by one month, optionally a different balance or status."""
    from .parser import parse_record
    parsed = parse_record(record)
    acct = parsed["consumer_account_number"].strip()
    cur_profile = parsed["payment_history_profile"]
    return _record(
        acct,
        parsed["portfolio_type"].strip(),
        status or parsed["account_status"].strip(),
        parsed["payment_rating"].strip(),
        profile if profile is not None else cur_profile[1:] + "0",
        balance if balance is not None else int(parsed["current_balance"]),
        int(parsed["amount_past_due"]),
        dofd=parsed["date_of_first_delinquency"].strip(),
        opened=parsed["date_opened"].strip(),
        last_payment="10012026",
    )


def build_dataset():
    """Return (furnished_text, prior_text, servicing_rows, disputes)."""
    clean_profile = "0" * 24
    late_profile = "1" + "0" * 23

    furnished = [
        # Clean current personal loan.
        _record("PL-1001", "I", "11", "0", clean_profile, 8500, 0),
        # 30 days past due, DOFD present — clean.
        _record("PL-1002", "I", "71", "1", late_profile, 4200, 450,
                dofd="10012026"),
        # DEFECT: derogatory status with no date of first delinquency.
        _record("PL-1003", "I", "71", "1", late_profile, 6100, 300),
        # Clean current student loan.
        _record("SL-2001", "I", "11", "0", clean_profile, 12400, 0),
        # DEFECT: amount past due exceeds the current balance.
        _record("SL-2002", "I", "71", "1", late_profile, 500, 900,
                dofd="10012026"),
        # DEFECT: current account still carrying an amount past due.
        _record("HL-3001", "M", "11", "0", clean_profile, 185000, 200),
        # DEFECT: date of first delinquency after the information date.
        _record("HL-3002", "M", "71", "1", late_profile, 92000, 1200,
                dofd="12022026"),
        # Clean current credit card.
        _record("CC-4001", "R", "11", "0", clean_profile, 2400, 0,
                credit_limit=8000),
        # DEFECT: payment history profile contains an invalid character.
        _record("CC-4002", "R", "11", "0", "Z" + "0" * 23, 1800, 0,
                credit_limit=5000),
        # DEFECT (month over month): balance jumped 140% in one month.
        _record("CC-4003", "R", "11", "0", clean_profile, 2400, 0,
                credit_limit=6000),
        # DEFECT (month over month): derogatory status cleared to
        # current with the DOFD unchanged.
        _record("PL-1005", "I", "11", "0", clean_profile, 3300, 0,
                dofd="10012026"),
        # Reconciliation variance: furnished balance differs from
        # servicing by $100.
        _record("CC-4004", "R", "11", "0", clean_profile, 3200, 0,
                credit_limit=9000),
    ]
    prior = [
        _prior(furnished[0]),
        _prior(furnished[1]),
        _prior(furnished[2]),
        _prior(furnished[3]),
        _prior(furnished[4]),
        _prior(furnished[5]),
        _prior(furnished[6]),
        _prior(furnished[7]),
        _prior(furnished[8]),
        # Prior-month balance was $1,000; this month it is $2,400.
        _prior(furnished[9], balance=1000),
        # Prior month this account was 30 days past due.
        _prior(furnished[10], status="71"),
        _prior(furnished[11]),
    ]
    servicing = [
        {"account_number": "PL-1001", "balance": 8500, "status": "11",
         "date_of_first_delinquency": "", "product": "personal loan"},
        {"account_number": "PL-1002", "balance": 4200, "status": "71",
         "date_of_first_delinquency": "10012026",
         "product": "personal loan"},
        {"account_number": "PL-1003", "balance": 6100, "status": "71",
         "date_of_first_delinquency": "10012026",
         "product": "personal loan"},
        {"account_number": "SL-2001", "balance": 12400, "status": "11",
         "date_of_first_delinquency": "", "product": "student loan"},
        {"account_number": "SL-2002", "balance": 500, "status": "71",
         "date_of_first_delinquency": "10012026",
         "product": "student loan"},
        {"account_number": "HL-3001", "balance": 185000, "status": "11",
         "date_of_first_delinquency": "", "product": "home loan"},
        {"account_number": "HL-3002", "balance": 92000, "status": "71",
         "date_of_first_delinquency": "10012026",
         "product": "home loan"},
        {"account_number": "CC-4001", "balance": 2400, "status": "11",
         "date_of_first_delinquency": "", "product": "credit card"},
        {"account_number": "CC-4002", "balance": 1800, "status": "11",
         "date_of_first_delinquency": "", "product": "credit card"},
        {"account_number": "CC-4003", "balance": 2400, "status": "11",
         "date_of_first_delinquency": "", "product": "credit card"},
        {"account_number": "PL-1005", "balance": 3300, "status": "11",
         "date_of_first_delinquency": "10012026",
         "product": "personal loan"},
        {"account_number": "CC-4004", "balance": 3100, "status": "11",
         "date_of_first_delinquency": "", "product": "credit card"},
        # Serviced but never furnished — a reconciliation variance.
        {"account_number": "PL-1004", "balance": 7700, "status": "11",
         "date_of_first_delinquency": "", "product": "personal loan"},
    ]
    disputes = [
        # Overdue: received Nov 1, due Dec 1, still open on Dec 8.
        new_dispute("ACDV-501", "ACDV", "PL-1002", date(2026, 11, 1),
                    "date_of_first_delinquency"),
        close_dispute(
            new_dispute("AUD-502", "AUD", "CC-4001", date(2026, 11, 20),
                        "current_balance"),
            "balance corrected to servicing value; file re-furnished",
            date(2026, 12, 2)),
    ]
    return ("\n".join(furnished) + "\n", "\n".join(prior) + "\n",
            servicing, disputes)
