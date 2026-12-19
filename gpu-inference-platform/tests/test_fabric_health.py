import pytest
from inference_platform.fabric_health import LinkSample, classify_link, pacing_rate, fabric_summary, reroute_candidates
def test_healthy(): assert classify_link(LinkSample("a",.5,.0001,10))["healthy"]
def test_congested(): assert "congested" in classify_link(LinkSample("a",.9,0,10))["issues"]
def test_errors_latency():
 r=classify_link(LinkSample("a",.5,.01,99)); assert set(r["issues"])=={"errors","latency"}
def test_bad_util():
 with pytest.raises(ValueError): classify_link(LinkSample("a",2,0,1))
def test_pacing_drops(): assert pacing_rate(.9)<pacing_rate(.1)
def test_pacing_floor(): assert pacing_rate(1.0)==100.0
def test_summary():
 s=fabric_summary([LinkSample("a",.5,0,10),LinkSample("b",.95,0,10)])
 assert s["healthy"]==1 and s["alert"] and s["bad_links"]==["b"]
def test_reroute_prefers_idle():
 ids=reroute_candidates([LinkSample("busy",.8,0,10),LinkSample("idle",.2,0,20),LinkSample("bad",.99,0,10)])
 assert ids==["idle","busy"]
