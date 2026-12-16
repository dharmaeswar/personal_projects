from governance.tagging import TagRule, CapturedEvent, validate, kpi_report

PLAN=[TagRule("page_view","/home",("campaign",)),
      TagRule("apply_submit","/apply",("product","value"),"marketing",True)]

def test_clean():
    ev=[CapturedEvent("page_view","/home",{"campaign":"a"},{"analytics":True}),
        CapturedEvent("apply_submit","/apply",{"product":"card","value":1},{"marketing":True})]
    assert validate(PLAN,ev)==[]

def test_missing_and_property():
    ev=[CapturedEvent("page_view","/home",{},{"analytics":True})]
    d=validate(PLAN,ev)
    assert "missing:/apply:apply_submit" in d and "property:/home:page_view:campaign" in d

def test_consent_gate():
    ev=[CapturedEvent("page_view","/home",{"campaign":"a"},{"analytics":False}),
        CapturedEvent("apply_submit","/apply",{"product":"c","value":1},{"marketing":True})]
    assert "consent:/home:page_view" in validate(PLAN,ev)

def test_duplicate_conversion_and_unplanned():
    ev=[CapturedEvent("page_view","/home",{"campaign":"a"},{"analytics":True}),
        CapturedEvent("apply_submit","/apply",{"product":"c","value":1},{"marketing":True}),
        CapturedEvent("apply_submit","/apply",{"product":"c","value":1},{"marketing":True}),
        CapturedEvent("mystery","/x",{},{"analytics":True})]
    d=validate(PLAN,ev)
    assert "duplicate-conversion:/apply:apply_submit" in d and "unplanned:/x:mystery" in d

def test_kpi():
    r=kpi_report(PLAN,[])
    assert r["planned"]==2 and r["defects"]==2
