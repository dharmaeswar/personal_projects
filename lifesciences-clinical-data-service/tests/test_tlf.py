from clinical_service import store, tlf

def seeded():
    conn = store.connect(); store.seed(conn); return conn

def test_dataset_shape_and_baseline():
    ds = tlf.build_analysis_dataset(seeded())
    assert len(ds) == 720
    base_rows = [d for d in ds if d["avisitn"] == 1]
    assert all(d["chg"] == 0.0 and d["anlfl"] == "" for d in base_rows)
    assert all(d["anlfl"] == "Y" for d in ds if d["avisitn"] > 1)

def test_summary_table_cells():
    table = tlf.summary_table(tlf.build_analysis_dataset(seeded()))
    # 3 studies x 3 params x 4 post-baseline visits
    assert len(table) == 36
    assert all(t["n"] == 16 for t in table)

def test_double_programming_validation_zero_mismatch():
    conn = seeded()
    table = tlf.summary_table(tlf.build_analysis_dataset(conn))
    assert tlf.validate_table_sql(conn, table) == []

def test_listing_and_figure():
    ds = tlf.build_analysis_dataset(seeded())
    assert len(tlf.listing(ds, "HGB", 20)) == 20
    fig = tlf.figure_data(tlf.summary_table(ds), "HGB")
    assert set(fig) == {"ST-101", "ST-102", "ST-103"}
    assert all(len(v) == 4 for v in fig.values())

def test_define_metadata_and_csv():
    meta = tlf.define_metadata()
    assert [m["variable"] for m in meta][-1] == "ANLFL"
    csv_text = tlf.table_to_csv(tlf.summary_table(tlf.build_analysis_dataset(seeded())))
    assert csv_text.count("\n") == 37  # header + 36 rows
