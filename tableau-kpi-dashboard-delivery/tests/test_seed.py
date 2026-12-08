import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tableau_delivery import seed

def test_generate_is_deterministic_and_counts():
    m1, c1, t1 = seed.generate()
    m2, c2, t2 = seed.generate()
    assert m1 == m2 and c1 == c2 and t1 == t2
    assert len(m1) == 240
    assert len(t1) == 4 * 6  # 4 product lines x 6 months
    assert len(c1) > 900

def test_planted_bad_rows_present():
    _, claims, _ = seed.generate()
    assert any(c["paid_amount"] < 0 for c in claims)
    assert any(c["member_id"] == "M-9999" for c in claims)
    ids = [c["claim_id"] for c in claims]
    assert len(ids) != len(set(ids))  # one duplicate id planted

def test_load_roundtrip(tmp_path):
    conn = seed.open_db(str(tmp_path / "t.db"))
    seed.load(conn, seed.generate())
    assert conn.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 240
    assert conn.execute("SELECT COUNT(*) FROM pmpm_targets").fetchone()[0] == 24
