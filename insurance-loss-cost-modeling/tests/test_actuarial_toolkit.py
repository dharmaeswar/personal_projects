from insurance_loss_cost.actuarial_toolkit import *
ROWS=[{"segment":"A","month":"2026-01","exposure":100,"premium":50000,"claims":30000},
      {"segment":"A","month":"2026-02","exposure":100,"premium":50000,"claims":35000},
      {"segment":"B","month":"2026-01","exposure":50,"premium":20000,"claims":10000},
      {"segment":"B","month":"2026-02","exposure":0,"premium":1,"claims":1}]
def test_rejects_bad_rows():
    _,rej=load_extract(ROWS); assert len(rej)==1
def test_segment_summary_sql():
    conn,_=load_extract(ROWS); s=segment_summary(conn)
    assert s[0]["segment"]=="A" and abs(s[0]["loss_ratio"]-0.65)<1e-9
    assert abs(s[0]["loss_cost"]-325)<1e-9
def test_validate_clean_and_dirty():
    conn,_=load_extract(ROWS); assert validate_extract(conn)==[]
    conn2,_=load_extract(ROWS+[{"segment":"C","month":"2026-01","exposure":10,"premium":100,"claims":500}])
    assert any("loss ratio" in f for f in validate_extract(conn2))
def test_validate_duplicates():
    conn,_=load_extract(ROWS+[{"segment":"A","month":"2026-01","exposure":1,"premium":10,"claims":1}])
    assert any("duplicate" in f for f in validate_extract(conn))
def test_trend_forecast_growth():
    trend,fc=trend_forecast([100*(1.01**i) for i in range(24)])
    assert abs(trend-12.68)<0.1 and len(fc)==12 and fc[-1]>fc[0]
def test_indicated_rate_change():
    assert abs(indicated_rate_change(0.70,0.70,0)-0)<1e-9
    assert indicated_rate_change(0.77,0.70,0)>9.9
def test_excel_export():
    conn,_=load_extract(ROWS); out=excel_export_csv(segment_summary(conn))
    assert out.splitlines()[0].startswith("segment,exposure") and "A,200" in out
def test_vba_macro():
    m=vba_refresh_macro(); assert "Sub RefreshPricing()" in m and "QueryTables.Add" in m
