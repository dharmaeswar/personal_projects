"""HEDIS member-engagement gap closure (synthetic).

Models clinical gap closure for HEDIS-style measures: each member has
open gaps, an engagement score from outreach history, and a closure
probability. Ranks members by expected closures per outreach dollar so
a Stars HEDIS engagement team works highest-value gaps first, and
projects measure-rate lift from a campaign. All data synthetic.
"""
from __future__ import annotations
import math, random

MEASURES = ["blood_pressure_control","diabetes_blood_sugar","breast_cancer_screening","colorectal_screening","diabetes_medication_adherence"]

def synthetic_members(n=2000, seed=22):
    rng=random.Random(seed); out=[]
    for i in range(n):
        gaps=[m for m in MEASURES if rng.random()<0.35]
        out.append({"member_id":i,"age":rng.randint(65,90),"chronic":rng.randint(0,5),
                    "prior_outreach":rng.randint(0,6),"responded":rng.random()<0.4,
                    "open_gaps":gaps})
    return out

def closure_probability(m):
    z=-1.2+0.25*m["prior_outreach"]+(0.8 if m["responded"] else 0)-0.15*m["chronic"]+0.01*(m["age"]-65)
    return 1/(1+math.exp(-z))

def expected_closures(m): return closure_probability(m)*len(m["open_gaps"])

def rank_members(members, cost_per_outreach=12.0):
    scored=[(expected_closures(m)/cost_per_outreach,m) for m in members if m["open_gaps"]]
    return [m for _,m in sorted(scored,key=lambda t:-t[0])]

def measure_rates(members):
    rates={}
    for meas in MEASURES:
        denom=[m for m in members]  # synthetic: all eligible
        closed=sum(1 for m in denom if meas not in m["open_gaps"])
        rates[meas]=closed/len(denom) if denom else 0.0
    return rates

def campaign_lift(members, top_k=500):
    """Projected rate lift if top_k ranked members are outreached."""
    ranked=rank_members(members)[:top_k]
    lift={}
    for meas in MEASURES:
        gain=sum(closure_probability(m) for m in ranked if meas in m["open_gaps"])
        lift[meas]=gain/len(members) if members else 0.0
    return lift

def validate(members):
    assert all(0<=closure_probability(m)<=1 for m in members)
    assert all(set(m["open_gaps"])<=set(MEASURES) for m in members)
    return True
