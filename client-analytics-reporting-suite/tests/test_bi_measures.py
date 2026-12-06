import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from client_analytics import analysis, bi_measures, data, ingest, validate


def _valid(tmp_path):
    conn = ingest.open_db(str(tmp_path / "test.db"))
    ingest.load(conn, data.generate())
    valid, _ = validate.validate_transactions(conn)
    return conn, valid


def _measures(tmp_path):
    conn, valid = _valid(tmp_path)
    monthly = analysis.month_over_month(analysis.kpi_by_month(valid))
    channels = analysis.kpi_by_channel(valid)
    return conn, valid, bi_measures.compute_measures(monthly, channels)


def test_total_volume_matches_monthly_sum(tmp_path):
    conn, valid, measures = _measures(tmp_path)
    assert measures["total_volume"] == round(
        sum(r["volume"] for r in measures["monthly"]), 2)
    assert measures["total_txns"] == len(valid)
    assert measures["total_volume"] > 0


def test_mom_first_month_is_none_rest_are_floats(tmp_path):
    _, _, measures = _measures(tmp_path)
    assert measures["monthly"][0]["volume_change_pct"] is None
    assert all(isinstance(r["volume_change_pct"], float)
               for r in measures["monthly"][1:])


def test_running_total_ends_at_total_volume(tmp_path):
    _, _, measures = _measures(tmp_path)
    totals = [r["running_total"] for r in measures["monthly"]]
    assert totals[-1] == measures["total_volume"]
    assert all(b >= a for a, b in zip(totals, totals[1:]))


def test_channel_shares_sum_to_100(tmp_path):
    _, _, measures = _measures(tmp_path)
    assert abs(sum(c["share_of_total_pct"] for c in measures["channels"])
               - 100.0) < 0.05
    assert abs(sum(m["share_of_total_pct"] for m in measures["monthly"])
               - 100.0) < 0.05


def test_safe_divide_returns_none_on_zero_denominator():
    assert bi_measures.safe_divide(10, 0) is None
    assert bi_measures.safe_divide(10, None) is None
    assert bi_measures.safe_divide(10, 4) == 2.5


def test_catalogue_lists_five_dax_style_measures(tmp_path):
    _, _, measures = _measures(tmp_path)
    names = [c["measure"] for c in measures["catalogue"]]
    assert names == ["Total Volume", "MoM % Change", "Running Total",
                     "Channel Share %", "Avg Ticket"]
    assert all("=" in c["dax_style"] for c in measures["catalogue"])


def test_star_schema_fact_matches_valid_rows(tmp_path):
    conn, valid, _ = _measures(tmp_path)
    files = bi_measures.export_star_schema(conn, valid, str(tmp_path / "star"))
    assert files == ["dim_account.csv", "dim_channel.csv", "dim_client.csv",
                     "dim_month.csv", "fact_transactions.csv"]
    import csv
    with open(tmp_path / "star" / "fact_transactions.csv") as f:
        fact = list(csv.DictReader(f))
    assert len(fact) == len(valid)
    assert set(fact[0]) == {"txn_id", "client_id", "account_id", "month",
                            "channel", "txn_type", "amount"}
    assert {r["month"] for r in fact} == {
        "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"}


def test_star_schema_dimensions(tmp_path):
    conn, valid, _ = _measures(tmp_path)
    bi_measures.export_star_schema(conn, valid, str(tmp_path / "star"))
    import csv
    with open(tmp_path / "star" / "dim_client.csv") as f:
        assert len(list(csv.DictReader(f))) == 60
    with open(tmp_path / "star" / "dim_channel.csv") as f:
        assert {r["channel"] for r in csv.DictReader(f)} == {
            "Online", "Branch", "Mobile", "Phone"}


def test_measures_match_sql(tmp_path):
    conn, _, measures = _measures(tmp_path)
    assert bi_measures.validate_measures_against_sql(conn, measures) == []


def test_measures_csvs_written(tmp_path):
    _, _, measures = _measures(tmp_path)
    files = bi_measures.write_measures_csv(measures, str(tmp_path / "out"))
    assert files == ["measures_by_channel.csv", "measures_by_month.csv",
                     "measures_catalogue.csv"]
