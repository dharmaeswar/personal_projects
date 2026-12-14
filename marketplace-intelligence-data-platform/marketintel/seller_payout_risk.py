"""Seller payout risk scoring and model validation (synthetic data)."""
from dataclasses import dataclass
import math, random, statistics

@dataclass(frozen=True)
class Seller:
    seller_id:str; tenure_days:int; orders:int; refund_rate:float; dispute_rate:float; payout_amount:float; account_changes:int; label:int

def seed_sellers(n=600, seed=42):
    rng=random.Random(seed); out=[]
    for i in range(n):
        tenure=rng.randint(1,900); orders=rng.randint(1,500)
        refund=min(.4,abs(rng.gauss(.04,.04))); dispute=min(.3,abs(rng.gauss(.015,.02)))
        payout=round(rng.lognormvariate(6,1),2); changes=rng.randint(0,5)
        z=-3+2.2*refund+3*dispute+.25*changes+max(0,90-tenure)/120+max(0,payout-2000)/4000
        p=1/(1+math.exp(-z)); label=int(rng.random()<p)
        out.append(Seller(f"S{i:04d}",tenure,orders,round(refund,4),round(dispute,4),payout,changes,label))
    return out

def score(s):
    z=-3+2.2*s.refund_rate+3*s.dispute_rate+.25*s.account_changes+max(0,90-s.tenure_days)/120+max(0,s.payout_amount-2000)/4000
    return 1/(1+math.exp(-z))

def decision(s, threshold=.18):
    p=score(s)
    return {"seller_id":s.seller_id,"risk_score":round(p,4),"action":"review" if p>=threshold else "release","payout_amount":s.payout_amount}

def auc(rows):
    pos=[score(s) for s in rows if s.label]; neg=[score(s) for s in rows if not s.label]
    if not pos or not neg: return .5
    wins=sum((p>n)+.5*(p==n) for p in pos for n in neg)
    return wins/(len(pos)*len(neg))

def calibration(rows,bins=5):
    out=[]
    for b in range(bins):
        lo,hi=b/bins,(b+1)/bins
        part=[s for s in rows if lo<=score(s)<hi or (b==bins-1 and score(s)==1)]
        if part: out.append({"bin":f"{lo:.1f}-{hi:.1f}","n":len(part),"predicted":round(statistics.mean(score(s) for s in part),4),"observed":round(statistics.mean(s.label for s in part),4)})
    return out

def report(rows=None):
    rows=rows or seed_sellers(); decisions=[decision(s) for s in rows]
    return {"sellers":len(rows),"review":sum(d["action"]=="review" for d in decisions),"review_rate":round(statistics.mean(d["action"]=="review" for d in decisions),4),"auc":round(auc(rows),4),"calibration":calibration(rows),"payout_at_risk":round(sum(d["payout_amount"] for d in decisions if d["action"]=="review"),2)}
