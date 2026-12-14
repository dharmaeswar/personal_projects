"""Merchant fraud-protection rules: configurable filters, ML score, simulation."""
from dataclasses import dataclass, field

@dataclass
class Rule:
    name: str; field: str; op: str; value: float; action: str; enabled: bool = True
    def matches(self, txn):
        if not self.enabled or self.field not in txn: return False
        x = float(txn[self.field])
        return {">": x>self.value, ">=": x>=self.value, "<": x<self.value, "<=": x<=self.value, "==": x==self.value}[self.op]

@dataclass
class FraudEngine:
    rules: list = field(default_factory=list)
    review_score: float = 0.70
    block_score: float = 0.90
    events: list = field(default_factory=list)  # Kafka-shaped decision events
    def evaluate(self, txn):
        hits=[r.name for r in self.rules if r.matches(txn)]
        actions=[r.action for r in self.rules if r.matches(txn)]
        score=float(txn.get("ml_score",0))
        decision="allow"
        if "block" in actions or score>=self.block_score: decision="block"
        elif "review" in actions or score>=self.review_score: decision="review"
        result={"txn_id":txn.get("id"),"decision":decision,"rule_hits":hits,"ml_score":score}
        self.events.append({"topic":"fraud.decisions","value":result})
        return result
    def simulate(self, rule, txns):
        """Rule simulation: impact before enabling, without emitting events."""
        sim=FraudEngine(rules=self.rules+[rule],review_score=self.review_score,block_score=self.block_score)
        before=[self._decide(t) for t in txns]; after=[sim._decide(t) for t in txns]
        changed=sum(1 for a,b in zip(before,after) if a!=b)
        fraud_caught=sum(1 for t,a,b in zip(txns,before,after) if t.get("is_fraud") and a=="allow" and b!="allow")
        false_blocks=sum(1 for t,a,b in zip(txns,before,after) if not t.get("is_fraud") and a=="allow" and b=="block")
        return {"changed":changed,"fraud_caught":fraud_caught,"false_blocks":false_blocks,"total":len(txns)}
    def _decide(self, txn):
        e=FraudEngine(rules=self.rules,review_score=self.review_score,block_score=self.block_score)
        return e.evaluate(txn)["decision"]
    def dashboard(self):
        from collections import Counter
        c=Counter(e["value"]["decision"] for e in self.events)
        return {"total":len(self.events),"by_decision":dict(c)}
