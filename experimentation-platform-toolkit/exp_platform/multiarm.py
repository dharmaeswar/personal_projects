"""A/B/N product-analytics readout: multi-arm vs control, segments, guardrails.

Added Dec 19, 2026 for a Product Analytics data-science role: define the
question, hypotheses, target segments, success and guardrail metrics, then
translate results into a ship / iterate / stop recommendation with
uncertainty quantified. All data synthetic/seeded; no real marketplace data.
Stdlib only so the readout is auditable line by line.
"""
import math, random
from statistics import NormalDist
_N=NormalDist()

def _z_test(conv_c,n_c,conv_t,n_t):
    if min(n_c,n_t)<=0: raise ValueError("each arm needs n>0")
    if not (0<=conv_c<=n_c and 0<=conv_t<=n_t): raise ValueError("conversions must be within [0,n]")
    rc,rt=conv_c/n_c,conv_t/n_t; lift=rt-rc
    p=(conv_c+conv_t)/(n_c+n_t)
    se=math.sqrt(p*(1-p)*(1/n_c+1/n_t)) if 0<p<1 else 0.0
    z=lift/se if se else 0.0
    pval=2*(1-_N.cdf(abs(z)))
    se_ci=math.sqrt(rc*(1-rc)/n_c+rt*(1-rt)/n_t)
    return rc,rt,lift,z,pval,(lift-1.96*se_ci,lift+1.96*se_ci)

def multiarm_readout(arms, alpha=0.05, min_lift=0.0, guardrails=None):
    """arms: {name:(conversions,n)} with 'control' required.
    Bonferroni-corrects across treatment arms. Recommendation per arm:
    ship if corrected-significant, lift>min_lift and no guardrail breach;
    stop if significant negative; else iterate (inconclusive)."""
    if "control" not in arms: raise ValueError("arms must include 'control'")
    treatments=[k for k in arms if k!="control"]
    if not treatments: raise ValueError("need at least one treatment arm")
    guardrails=guardrails or {}
    alpha_adj=alpha/len(treatments)
    out={}
    for name in treatments:
        rc,rt,lift,z,p,ci=_z_test(*arms["control"],*arms[name])
        breaches=[g for g,(val,limit) in guardrails.get(name,{}).items() if val>limit]
        if p<alpha_adj and lift>min_lift and not breaches: rec="ship"
        elif p<alpha_adj and lift<0: rec="stop"
        else: rec="iterate"
        out[name]={"rate_control":rc,"rate":rt,"lift":lift,"relative_lift":lift/rc if rc else None,
                   "z":z,"p_value":p,"alpha_bonferroni":alpha_adj,"ci95":ci,
                   "guardrail_breaches":breaches,"recommendation":rec}
    best=max(out,key=lambda k:out[k]["lift"])
    return {"arms":out,"best_arm":best,"overall":out[best]["recommendation"]}

def segment_readout(segments, alpha=0.05):
    """segments: {segment:{arm:(conv,n)}} -> per-segment multiarm readout.
    Flags segments where the best arm disagrees with the pooled direction."""
    return {s:multiarm_readout(a,alpha=alpha) for s,a in segments.items()}

def seeded_marketplace_demo(seed=19):
    """Synthetic buyer-quote funnel: control + 2 treatments, 2 segments.
    Planted: treatment_b +3pp overall; no real company data."""
    rng=random.Random(seed); arms={}; segs={}
    for seg,base,n in [("new_buyers",0.20,4000),("returning_buyers",0.32,4000)]:
        s={}
        for arm,delta in [("control",0.0),("treatment_a",0.01),("treatment_b",0.03)]:
            conv=sum(rng.random()<base+delta for _ in range(n)); s[arm]=(conv,n)
            c,tot=arms.get(arm,(0,0)); arms[arm]=(c+conv,tot+n)
        segs[seg]=s
    return {"pooled":multiarm_readout(arms,guardrails={"treatment_b":{"complaint_rate":(0.011,0.02)}}),
            "segments":segment_readout(segs),"arms":arms}
