from venmo.fraud_protection import FraudEngine, Rule
def eng(): return FraudEngine(rules=[Rule("high-amount","amount",">",5000,"review"),Rule("velocity","txns_1h",">=",10,"block")])
def test_allow(): assert eng().evaluate({"id":1,"amount":50,"txns_1h":1,"ml_score":0.1})["decision"]=="allow"
def test_rule_review(): assert eng().evaluate({"id":2,"amount":6000,"txns_1h":1,"ml_score":0.1})["decision"]=="review"
def test_rule_block(): assert eng().evaluate({"id":3,"amount":50,"txns_1h":12,"ml_score":0.1})["decision"]=="block"
def test_ml_block(): assert eng().evaluate({"id":4,"amount":50,"txns_1h":1,"ml_score":0.95})["decision"]=="block"
def test_disabled_rule():
    e=FraudEngine(rules=[Rule("off","amount",">",1,"block",enabled=False)])
    assert e.evaluate({"amount":99,"ml_score":0})["decision"]=="allow"
def test_simulation():
    txns=[{"amount":900,"ml_score":0.1,"is_fraud":True},{"amount":900,"ml_score":0.1,"is_fraud":False},{"amount":10,"ml_score":0.1,"is_fraud":False}]
    r=eng().simulate(Rule("amt800","amount",">",800,"block"),txns)
    assert r=={"changed":2,"fraud_caught":1,"false_blocks":1,"total":3}
def test_events_dashboard():
    e=eng(); e.evaluate({"amount":50,"txns_1h":1,"ml_score":0}); e.evaluate({"amount":50,"txns_1h":1,"ml_score":0.99})
    assert e.dashboard()=={"total":2,"by_decision":{"allow":1,"block":1}}
