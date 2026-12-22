from stars.hedis_engagement import *
def test_synthetic_deterministic():
    assert synthetic_members(10)==synthetic_members(10)
def test_prob_bounds():
    assert validate(synthetic_members(200))
def test_responded_higher():
    base={"age":70,"chronic":1,"prior_outreach":2,"responded":False,"open_gaps":["x"]}
    assert closure_probability({**base,"responded":True})>closure_probability(base)
def test_rank_excludes_no_gaps():
    ms=synthetic_members(500)
    assert all(m["open_gaps"] for m in rank_members(ms))
def test_rank_sorted():
    ms=rank_members(synthetic_members(500))
    vals=[expected_closures(m) for m in ms]
    assert vals==sorted(vals,reverse=True)
def test_rates_bounds():
    assert all(0<=v<=1 for v in measure_rates(synthetic_members(500)).values())
def test_lift_nonnegative():
    assert all(v>=0 for v in campaign_lift(synthetic_members(500)).values())
def test_lift_increases_with_k():
    ms=synthetic_members(1000)
    assert sum(campaign_lift(ms,800).values())>=sum(campaign_lift(ms,100).values())
def test_expected_closures():
    m={"age":70,"chronic":0,"prior_outreach":0,"responded":False,"open_gaps":["a","b"]}
    assert abs(expected_closures(m)-2*closure_probability(m))<1e-9
def test_measures_known():
    assert len(MEASURES)==5
