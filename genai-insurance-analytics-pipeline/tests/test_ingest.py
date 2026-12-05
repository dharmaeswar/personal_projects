import sqlite3

from genai_pipeline import ingest, seed


def test_seed_counts_deterministic(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    counts = seed.generate(str(data_dir))
    assert counts == {"policies": 60, "claims": 180, "premiums": 720}
    again = seed.generate(str(data_dir))
    assert again == counts


def test_ingest_loads_all_rows_and_quarantines_none(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    seed.generate(str(data_dir))
    db = str(tmp_path / "warehouse.db")
    result = ingest.ingest(str(data_dir), db)
    assert result["counts"] == {"policies": 60, "claims": 180,
                                "premiums": 720}
    assert result["quarantine"] == []


def test_ingest_quarantines_unknown_policy_claim(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    seed.generate(str(data_dir))
    with open(data_dir / "claims.csv", "a") as fh:
        fh.write("C9999,P9999,STD,Other,2025-03-01,10,100.00,approved\n")
    db = str(tmp_path / "warehouse.db")
    result = ingest.ingest(str(data_dir), db)
    assert result["counts"]["claims"] == 180
    assert ("claims", "C9999", "unknown policy_id") in result["quarantine"]


def test_ingest_quarantines_bad_date_and_negative_amount(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    seed.generate(str(data_dir))
    with open(data_dir / "claims.csv", "a") as fh:
        fh.write("C9998,P0001,STD,Other,2025-13-40,10,100.00,approved\n")
        fh.write("C9997,P0001,STD,Other,2025-03-01,10,-5.00,approved\n")
    db = str(tmp_path / "warehouse.db")
    result = ingest.ingest(str(data_dir), db)
    reasons = {q[1]: q[2] for q in result["quarantine"]}
    assert reasons["C9998"] == "bad filed_date"
    assert reasons["C9997"] == "negative amount or duration"
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM stg_claims").fetchone()[0] == 180
