"""Synthetic CPG retail lakehouse patterns (local pandas, no Azure/Databricks/NetSuite).

Bronze ERP/retail/3PL feeds -> silver CDC merge + SCD2 store master -> gold
sell-through by week/store/product, with governance/quality checks.
"""
import pandas as pd

def cdc_merge(current, changes, key="sku", ts="updated_at"):
    """Apply insert/update/delete CDC rows, keeping latest per key."""
    cur=current.copy(); ch=changes.sort_values(ts)
    for _,r in ch.iterrows():
        cur=cur[cur[key]!=r[key]]
        if r.get("op","U")!="D":
            cur=pd.concat([cur,pd.DataFrame([{c:r[c] for c in current.columns}])],ignore_index=True)
    return cur.sort_values(key).reset_index(drop=True)

def scd2(existing, incoming, key="store_id", eff="2026-12-12"):
    """Close changed rows, open new versions; unchanged rows untouched."""
    out=existing.copy(); out["is_current"]=out.get("is_current",True)
    for _,r in incoming.iterrows():
        m=(out[key]==r[key])&(out["is_current"])
        if m.any():
            row=out[m].iloc[0]
            if all(str(row[c])==str(r[c]) for c in incoming.columns if c!=key):
                continue
            out.loc[m,["effective_to","is_current"]]=[eff,False]
        nr={c:r[c] for c in incoming.columns}; nr.update(effective_from=eff,effective_to=None,is_current=True)
        out=pd.concat([out,pd.DataFrame([nr])],ignore_index=True)
    return out

def gold_sell_through(sales, stores):
    cur=stores[stores["is_current"]][["store_id","region"]]
    d=sales.merge(cur,on="store_id",how="left")
    d["revenue"]=d["units"]*d["price"]
    return (d.groupby(["week","region","sku"],as_index=False)
             .agg(units=("units","sum"),revenue=("revenue","sum"))
             .sort_values(["week","region","sku"]).reset_index(drop=True))

def quality_report(sales, gold):
    issues=[]
    if sales["units"].lt(0).any(): issues.append("negative_units")
    if sales.duplicated(["week","store_id","sku"]).any(): issues.append("duplicate_grain")
    if sales[["week","store_id","sku"]].isna().any().any(): issues.append("null_key")
    if abs(sales.assign(r=sales.units*sales.price)["r"].sum()-gold["revenue"].sum())>0.01:
        issues.append("gold_reconciliation")
    return issues

def access_allowed(role, table, grants):
    return table in grants.get(role,set())
