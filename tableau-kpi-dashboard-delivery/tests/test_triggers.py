import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tableau_delivery import kpi, seed, triggers


def _conn(tmp_path):
    conn = seed.open_db(str(tmp_path / "t.db"))
    seed.load(conn, seed.generate())
    kpi.validate_claims(conn)
    return conn


def test_scores_cover_all_members_once(tmp_path):
    conn = _conn(tmp_path)
    scores, summary = triggers.trigger_report(conn)
    assert len(scores) == 240
    assert len({s["member_id"] for s in scores}) == 240
    assert summary["members_scored"] == 240


def test_scores_sorted_descending_and_tiers_partition(tmp_path):
    conn = _conn(tmp_path)
    scores, summary = triggers.trigger_report(conn)
    vals = [s["score"] for s in scores]
    assert vals == sorted(vals, reverse=True)
    assert (summary["high_priority"] + summary["medium_priority"]
            + summary["low_priority"]) == 240
    for s in scores:
        expect = ("High" if s["score"] >= 8.0 else
                  "Medium" if s["score"] >= 4.0 else "Low")
        assert s["tier"] == expect


def test_bad_claims_never_enter_scores(tmp_path):
    conn = _conn(tmp_path)
    scores, _ = triggers.trigger_report(conn)
    by_member = {s["member_id"]: s for s in scores}
    # The -250.00 planted claim belongs to M-0001; its paid must exclude it.
    rows = conn.execute(
        "SELECT ROUND(SUM(paid_amount), 2) FROM claims WHERE member_id = ?"
        " AND status = 'paid' AND claim_id NOT IN"
        " (SELECT claim_id FROM exceptions)",
        ("M-0001",)).fetchone()[0]
    assert by_member["M-0001"]["paid"] == rows
    # M-9999 (unknown member) has no score row at all.
    assert "M-9999" not in by_member


def test_modelled_savings_is_ten_percent_of_high_paid(tmp_path):
    conn = _conn(tmp_path)
    scores, summary = triggers.trigger_report(conn)
    high_paid = round(sum(s["paid"] for s in scores
                          if s["tier"] == "High"), 2)
    assert summary["high_priority_paid"] == high_paid
    assert summary["modelled_savings_10pct"] == round(0.10 * high_paid, 2)
    assert summary["high_priority"] > 0


def test_top_member_fields_are_complete(tmp_path):
    conn = _conn(tmp_path)
    scores, _ = triggers.trigger_report(conn)
    top = scores[0]
    for key in ("member_id", "product_line", "channel", "claims", "paid",
                "denied", "months_active", "recent_paid", "score", "tier"):
        assert key in top
    assert top["claims"] >= 4 and top["paid"] > 0
    assert top["tier"] in ("High", "Medium", "Low")
