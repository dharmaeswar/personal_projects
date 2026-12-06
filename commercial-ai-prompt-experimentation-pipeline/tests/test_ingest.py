import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from prompt_lab.ingest import init_db, ingest
from prompt_lab.mart import build_mart, mart_rows, reconcile
from prompt_lab.seed import seed_data


def test_ingest_loads_all_seeded_rows():
    products, hcps, calls = seed_data()
    conn = init_db(":memory:")
    loaded, quarantined = ingest(conn, products, hcps, calls)
    assert loaded == {"products": 6, "hcps": 40, "calls": 240}
    assert quarantined == {"products": 0, "hcps": 0, "calls": 0}
    assert conn.execute("SELECT COUNT(*) FROM stg_calls").fetchone()[0] == 240


def test_ingest_quarantines_bad_rows():
    products, hcps, calls = seed_data()
    bad = list(calls)
    bad.append({"call_id": "C9999", "hcp_id": "H999", "product_id": "P01",
                "call_date": "2026-11-05", "duration_min": 10,
                "samples_given": 2, "follow_up": "no", "territory": "Raleigh"})
    bad.append({"call_id": "C9998", "hcp_id": "H001", "product_id": "P99",
                "call_date": "2026-11-05", "duration_min": 10,
                "samples_given": 2, "follow_up": "no", "territory": "Raleigh"})
    bad.append({"call_id": "C9997", "hcp_id": "H001", "product_id": "P01",
                "call_date": "2026-13-40", "duration_min": 10,
                "samples_given": 2, "follow_up": "no", "territory": "Raleigh"})
    bad.append({"call_id": "C9996", "hcp_id": "H001", "product_id": "P01",
                "call_date": "2026-11-05", "duration_min": -5,
                "samples_given": 2, "follow_up": "no", "territory": "Raleigh"})
    conn = init_db(":memory:")
    loaded, quarantined = ingest(conn, products, hcps, bad)
    assert loaded["calls"] == 240
    assert quarantined["calls"] == 4
    reasons = {r[0] for r in conn.execute("SELECT reason FROM quarantine").fetchall()}
    assert reasons == {"unknown hcp_id", "unknown product_id", "bad call_date",
                       "negative duration or samples"}


def test_mart_reconciles_with_staging():
    products, hcps, calls = seed_data()
    conn = init_db(":memory:")
    ingest(conn, products, hcps, calls)
    build_mart(conn)
    rows = mart_rows(conn)
    assert rows
    assert sum(r["calls"] for r in rows) == 240
    for check in reconcile(conn):
        assert check["status"] == "PASS", check


def test_seed_is_deterministic():
    a = seed_data()
    b = seed_data()
    assert a == b
    _, _, calls = a
    assert len({c["call_id"] for c in calls}) == 240
