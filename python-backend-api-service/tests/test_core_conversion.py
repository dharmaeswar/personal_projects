from payments_api.core_conversion import plan_conversion, CHECKLIST
SRC=[{"customer_id":"C1","account_id":"A1","product":"CHECKING","balance":"100.00"},
     {"customer_id":"C1","account_id":"A2","product":"SAVINGS","balance":"50.00"}]
TGT=[{"customer_id":"C1","account_id":"A1","product_code":"DDA","balance":"100.00"},
     {"customer_id":"C1","account_id":"A2","product_code":"SAV","balance":"50.00"}]
def test_clean_reconciles():
    r=plan_conversion(SRC,TGT,set(CHECKLIST)); assert r["reconciled"] and not r["cutover_blockers"]
def test_balance_break_blocks():
    bad=[dict(TGT[0],balance="99.00"),TGT[1]]; r=plan_conversion(SRC,bad,set(CHECKLIST))
    assert not r["reconciled"] and "conversion-breaks-open" in r["cutover_blockers"]
def test_unmapped_product_named():
    r=plan_conversion([{"customer_id":"C1","account_id":"A9","product":"CRYPTO","balance":"10"}],[],set(CHECKLIST))
    assert any("unmapped product" in b for b in r["breaks"])
def test_missing_and_extra_named():
    r=plan_conversion(SRC,[TGT[0],{"customer_id":"C2","account_id":"A7","product_code":"DDA","balance":"1"}],set(CHECKLIST))
    assert any("missing target" in b for b in r["breaks"]) and any("extra target" in b for b in r["breaks"])
def test_checklist_gates_cutover():
    r=plan_conversion(SRC,TGT,{"mapping-signed-off"}); assert len(r["cutover_blockers"])==4
def test_duplicate_source_named():
    r=plan_conversion([SRC[0],SRC[0]],TGT,set(CHECKLIST))
    assert any("duplicate source" in b for b in r["breaks"])
