from research_assistant.portfolio import *
def test_seeded(): assert len(seeded_managers())==18
def test_assets(): assert set(asset_exposures(seeded_managers()))==set(ASSETS)
def test_weights(): assert abs(sum(asset_exposures(seeded_managers()).values())-1)<1e-5
def test_stats(): s=manager_stats(seeded_managers()[0]); assert s["volatility"]>=0 and "info_ratio" in s
def test_contrib_sorted(): c=contribution(seeded_managers()); assert c[0]["contribution"]>=c[-1]["contribution"]
def test_report(): r=portfolio_report(); assert r["managers"]==18 and len(r["top_contributors"])==5
def test_flags_list(): assert isinstance(due_diligence_flags(seeded_managers()),list)
def test_deterministic(): assert portfolio_report()==portfolio_report()
