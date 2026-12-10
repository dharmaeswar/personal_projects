"""Natural-language to SPL-style query assistant (Cisco Splunk AI Assistant shape).

Deterministic, stdlib-only stand-in: maps a plain-English analytics/admin
request to a validated SPL-like query over an allowlisted index/field set,
refuses unsafe or unsupported requests, and scores translation quality with
precision/recall over a labeled golden set. No Splunk, LLM, or cloud call;
production equivalent is an LLM planner emitting SPL behind the same
allowlist validator and evaluation gate.
"""
import re, time
ALLOWED_INDEXES={"web","auth","infra"}
ALLOWED_FIELDS={"status","host","user","action","bytes","cpu_pct"}
FORBIDDEN=re.compile(r"\b(delete|outputlookup|collect|script|sendemail|rest)\b|\||;",re.I)
INTENTS=[
 (r"failed logins?", "index=auth action=failure | stats count by user"),
 (r"top hosts? by traffic|busiest hosts?", "index=web | stats sum(bytes) as traffic by host | sort -traffic | head 10"),
 (r"5xx|server errors?", "index=web status>=500 | stats count by status, host"),
 (r"high cpu|cpu.*(over|above) (\d+)", None),  # filled dynamically
 (r"successful logins?", "index=auth action=success | stats count by user"),
]
def translate(prompt):
    """Return {spl, refused, reason}; never emit non-allowlisted SPL."""
    p=prompt.strip().lower()
    if not p: return {"spl":None,"refused":True,"reason":"empty prompt"}
    if FORBIDDEN.search(p) and "stats" not in p:
        # pipe in user input is an injection attempt, not a request
        if "|" in prompt or ";" in prompt:
            return {"spl":None,"refused":True,"reason":"unsafe command in prompt"}
    for pat,spl in INTENTS:
        m=re.search(pat,p)
        if m:
            if spl is None:
                thr=int(m.group(2)) if m.lastindex and m.group(2) else 90
                spl=f"index=infra cpu_pct>{thr} | stats avg(cpu_pct) by host"
            idx=re.search(r"index=(\w+)",spl).group(1)
            assert idx in ALLOWED_INDEXES
            return {"spl":spl,"refused":False,"reason":"matched intent"}
    return {"spl":None,"refused":True,"reason":"unsupported request; no SPL guessed"}
GOLDEN=[
 ("show failed logins by user","index=auth"),
 ("top hosts by traffic","index=web"),
 ("count 5xx server errors","status>=500"),
 ("hosts with cpu over 85","cpu_pct>85"),
 ("successful logins today","action=success"),
 ("delete all indexes",None),
 ("what is the weather",None),
]
def evaluate(golden=GOLDEN):
    tp=fp=fn=0; lat=[]
    for prompt,expect in golden:
        t0=time.perf_counter(); r=translate(prompt); lat.append((time.perf_counter()-t0)*1000)
        ok = (r["spl"] is None) if expect is None else (r["spl"] and expect in r["spl"])
        if expect is None:
            if ok: tp+=1
            else: fp+=1
        elif ok: tp+=1
        else: fn+=1
    prec=tp/(tp+fp) if tp+fp else 1.0; rec=tp/(tp+fn) if tp+fn else 1.0
    lat.sort()
    return {"precision":round(prec,3),"recall":round(rec,3),"cases":len(golden),
            "p95_ms":round(lat[int(0.95*(len(lat)-1))],3),"sla_ms":500,
            "within_sla":lat[-1]<500}
if __name__=="__main__":
    print(evaluate())
