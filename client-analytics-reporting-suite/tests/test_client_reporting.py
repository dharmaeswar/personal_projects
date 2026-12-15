from client_analytics.client_reporting import *
def test_validate_queues_bad():
    good,exc=validate(sample_rows()); assert len(exc)==2 and len(good)==8
def test_report_accounts_months():
    rep,_=monthly_report(sample_rows()); assert len(rep)==4
def test_excess_is_difference():
    rep,_=monthly_report(sample_rows())
    assert all(abs(r["excess_return"]-(r["portfolio_return"]-r["benchmark_return"]))<2e-6 for r in rep)
def test_contributions_reconcile():
    rep,_=monthly_report(sample_rows()); assert reconcile(rep)
def test_commentary_plain():
    rep,_=monthly_report(sample_rows()); lines=commentary(rep)
    assert len(lines)==4 and "benchmark" in lines[0]
def test_excel_csv_header():
    rep,_=monthly_report(sample_rows()); assert excel_csv(rep).splitlines()[0].startswith("account,month")
def test_duplicate_queued():
    rows=sample_rows()[:1]*2; good,exc=validate(rows); assert len(good)==1 and len(exc)==1
