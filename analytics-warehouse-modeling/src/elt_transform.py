"""Synthetic ELT transform: staging->mart, DQ gates. No Snowflake/dbt/Airflow claimed."""
def transform(rows):
    clean=[]; bad=[]
    seen=set()
    for r in rows:
        if not r.get("id") or r.get("amount") is None or r["amount"]<0: bad.append((r,"invalid")); continue
        if r["id"] in seen: bad.append((r,"duplicate")); continue
        seen.add(r["id"]); clean.append({"id":r["id"],"amount":round(float(r["amount"]),2),"region":str(r.get("region","unknown")).upper()})
    return clean,bad
def reconcile(src,mart): return round(sum(r["amount"] for r in src)-sum(r["amount"] for r in mart),2)
