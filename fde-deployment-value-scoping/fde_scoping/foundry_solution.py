"""Foundry-style operational solution model (synthetic, stdlib only).

Models the logic a forward deployed engineer builds: ontology object types
with links, ingest of structured/unstructured records, data-quality checks
with quarantine, transformation/business rules for risk and compliance
investigations, an operational workflow queue, and reporting aggregates.
No Palantir Foundry platform, customer system or real data is used or claimed.
"""
from dataclasses import dataclass, field

@dataclass
class ObjectType:
    name: str
    required: tuple
    links: tuple = ()

class Ontology:
    def __init__(self): self.types={}; self.objects={}
    def define(self, obj_type): self.types[obj_type.name]=obj_type
    def add(self, type_name, obj):
        spec=self.types[type_name]
        missing=[f for f in spec.required if obj.get(f) in (None,"")]
        if missing: return {"ok":False,"missing":missing}
        self.objects.setdefault(type_name,[]).append(obj); return {"ok":True}
    def linked(self, type_name, key, value):
        return [o for o in self.objects.get(type_name,[]) if o.get(key)==value]

def ingest(records, required):
    """Split raw records into clean rows and quarantined rows with reasons."""
    clean, quarantine=[],[]
    for r in records:
        reasons=[f"missing {f}" for f in required if r.get(f) in (None,"")]
        if isinstance(r.get("amount"),(int,float)) and r["amount"]<0: reasons.append("negative amount")
        (quarantine if reasons else clean).append({**r,"_reasons":reasons} if reasons else r)
    return clean, quarantine

def risk_score(record):
    """Transparent business rules for investigation triage (0-100)."""
    score=0; reasons=[]
    amt=record.get("amount",0) or 0
    if amt>=100000: score+=40; reasons.append("large amount")
    elif amt>=25000: score+=20; reasons.append("elevated amount")
    if record.get("counterparty_risk")=="high": score+=35; reasons.append("high-risk counterparty")
    if record.get("docs_complete") is False: score+=25; reasons.append("incomplete documents")
    return min(score,100), reasons

class InvestigationQueue:
    """Operational workflow: OPEN -> IN_REVIEW -> RESOLVED/ESCALATED."""
    TRANSITIONS={"OPEN":{"IN_REVIEW"},"IN_REVIEW":{"RESOLVED","ESCALATED"},"ESCALATED":{"IN_REVIEW"},"RESOLVED":set()}
    def __init__(self, threshold=50): self.threshold=threshold; self.cases=[]
    def triage(self, records):
        for r in records:
            score,reasons=risk_score(r)
            if score>=self.threshold:
                self.cases.append({"id":r.get("id"),"score":score,"reasons":reasons,"status":"OPEN"})
        return self.cases
    def move(self, case_id, target):
        for c in self.cases:
            if c["id"]==case_id:
                if target not in self.TRANSITIONS[c["status"]]: return False
                c["status"]=target; return True
        return False

def report(clean, quarantine, cases):
    total=sum((r.get("amount") or 0) for r in clean)
    return {"clean_rows":len(clean),"quarantined_rows":len(quarantine),
            "total_amount":round(total,2),"open_cases":sum(1 for c in cases if c["status"]=="OPEN"),
            "avg_case_score":round(sum(c["score"] for c in cases)/len(cases),1) if cases else 0.0}

def demo():
    onto=Ontology(); onto.define(ObjectType("Loan",("id","amount","borrower"),links=("Borrower",)))
    raw=[{"id":"L1","amount":150000,"borrower":"B1","counterparty_risk":"high","docs_complete":False},
         {"id":"L2","amount":5000,"borrower":"B2","docs_complete":True},
         {"id":"L3","amount":-10,"borrower":"B3"},
         {"id":"L4","borrower":"B4"}]
    clean,quar=ingest(raw,("id","amount","borrower"))
    for r in clean: onto.add("Loan",r)
    q=InvestigationQueue(); cases=q.triage(clean)
    return {**report(clean,quar,cases),"ontology_loans":len(onto.objects.get("Loan",[]))}

if __name__=="__main__":
    print(demo())
