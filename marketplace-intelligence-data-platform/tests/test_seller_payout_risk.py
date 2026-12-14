from marketintel.seller_payout_risk import *
def test_seed_deterministic(): assert seed_sellers(10)==seed_sellers(10)
def test_score_bounds(): assert all(0<score(s)<1 for s in seed_sellers(50))
def test_risk_direction():
 a=Seller("A",10,10,.3,.2,5000,4,1); b=Seller("B",800,400,.01,.001,200,0,0); assert score(a)>score(b)
def test_decision_threshold(): assert decision(Seller("A",10,10,.3,.2,5000,4,1))["action"]=="review"
def test_auc_range(): assert 0<=auc(seed_sellers())<=1
def test_calibration_counts(): assert sum(x["n"] for x in calibration(seed_sellers()))==600
def test_report(): r=report(); assert r["sellers"]==600 and r["review"]>0 and r["auc"]>.6
