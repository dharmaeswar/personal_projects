from fi_risk.alm import forecast, scenario_table, validate
def test_base_nii_positive(): assert forecast(0)["nii"]>0
def test_rows_cover_book(): assert len(forecast(0)["rows"])==4
def test_shock_changes_nii(): assert forecast(100)["nii"]!=forecast(0)["nii"]
def test_scenarios_sorted(): assert [r["shock_bp"] for r in scenario_table()]==[-100,-50,0,50,100,200]
def test_base_change_zero(): assert scenario_table()[2]["change"]==0
def test_validate(): assert validate()
