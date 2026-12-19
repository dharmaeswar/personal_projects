"""Governed pharmacy data products (added Dec 19, 2026 — UnitedHealth Group
Data Engineer, Minnetonka MN, board ID 104785212768).

M&R Finance-style governed products over synthetic pharmacy claims, prior
authorization, enrollment and formulary feeds: SQL/Python-shaped transforms
with data-quality checks, reconciliations, audit lineage, PHI masking, and
a SAS-modernization equivalence check (legacy SAS-style aggregation rules
re-implemented in Python and proven row-for-row equal on synthetic data).

All data is synthetic. No real member, claim, PHI, Medicare or UHG data.
No Snowflake/Azure account is contacted; warehouse DDL is shaped in SQL
strings and validated structurally by tests.
"""
import hashlib
import re
from collections import defaultdict

PHI_FIELDS = ("member_id", "member_name", "dob", "ssn_last4")


def mask_phi(row):
    """Return a copy with PHI fields hashed/masked; never mutates input."""
    out = dict(row)
    for f in PHI_FIELDS:
        if f in out and out[f] not in (None, ""):
            digest = hashlib.sha256(str(out[f]).encode()).hexdigest()[:12]
            out[f] = "MASKED-" + digest
    return out


def validate_enrollment(rows):
    """DQ: unique member_id, valid dates, plan present. Returns (good, bad)."""
    good, bad, seen = [], [], set()
    for r in rows:
        reasons = []
        if r["member_id"] in seen:
            reasons.append("duplicate member_id")
        seen.add(r["member_id"])
        if r["effective_date"] > r["term_date"]:
            reasons.append("effective_date after term_date")
        if not r.get("plan_code"):
            reasons.append("missing plan_code")
        (bad if reasons else good).append((r, reasons) if reasons else r)
    return good, bad


def join_claims_enrollment_formulary(claims, enrollment, formulary):
    """Governed join: claim -> enrolled member on fill date -> formulary tier.
    Unmatched claims are quarantined with reasons, never silently dropped."""
    enr = {e["member_id"]: e for e in enrollment}
    form = {f["ndc"]: f for f in formulary}
    joined, quarantined = [], []
    for c in claims:
        reasons = []
        e = enr.get(c["member_id"])
        if e is None or not (e["effective_date"] <= c["fill_date"] <= e["term_date"]):
            reasons.append("member not enrolled on fill_date")
        f = form.get(c["ndc"])
        if f is None:
            reasons.append("ndc not on formulary")
        elif f.get("prior_auth_required") and c.get("prior_auth_status") != "APPROVED":
            reasons.append("prior authorization not approved")
        if reasons:
            quarantined.append((c, reasons))
        else:
            joined.append({**c, "plan_code": e["plan_code"], "tier": f["tier"]})
    return joined, quarantined


def finance_aggregate(joined):
    """M&R Finance product: paid amount by plan/tier/month, PHI-free."""
    agg = defaultdict(lambda: {"claims": 0, "paid": 0.0})
    for r in joined:
        key = (r["plan_code"], r["tier"], r["fill_date"][:7])
        agg[key]["claims"] += 1
        agg[key]["paid"] = round(agg[key]["paid"] + r["paid_amount"], 2)
    return [{"plan_code": k[0], "tier": k[1], "month": k[2], **v}
            for k, v in sorted(agg.items())]


def legacy_sas_aggregate(joined):
    """Legacy SAS-style PROC SUMMARY equivalent, kept only as the
    modernization oracle: same grouping, written independently."""
    out = {}
    for r in joined:
        key = r["plan_code"] + "|" + str(r["tier"]) + "|" + r["fill_date"][:7]
        rec = out.setdefault(key, [0, 0.0])
        rec[0] += 1
        rec[1] = round(rec[1] + r["paid_amount"], 2)
    return out


def sas_modernization_check(joined):
    """Prove the Python product equals the legacy SAS-style output exactly."""
    modern = {"%s|%s|%s" % (r["plan_code"], r["tier"], r["month"]):
              [r["claims"], r["paid"]] for r in finance_aggregate(joined)}
    return modern == legacy_sas_aggregate(joined)


def reconcile(source_count, joined, quarantined):
    """Audit reconciliation: every source row is accounted for."""
    return {"source": source_count, "joined": len(joined),
            "quarantined": len(quarantined),
            "balanced": source_count == len(joined) + len(quarantined)}


def lineage_record(product, sources, joined, quarantined):
    """Audit lineage: product, sources, row counts, content checksum."""
    payload = "|".join(sorted(str(r.get("claim_id")) for r in joined))
    return {"product": product, "sources": list(sources),
            "joined_rows": len(joined), "quarantined_rows": len(quarantined),
            "checksum": hashlib.sha256(payload.encode()).hexdigest()[:16]}


SNOWFLAKE_DDL = """
CREATE TABLE IF NOT EXISTS GOVERNED.PHARMACY_FINANCE_MONTHLY (
  plan_code VARCHAR, tier NUMBER, month VARCHAR,
  claims NUMBER, paid NUMBER(14,2)
);
-- COPY INTO / MERGE shaped load; not executed against any account.
MERGE INTO GOVERNED.PHARMACY_FINANCE_MONTHLY t
USING STAGE.PHARMACY_FINANCE_MONTHLY s
ON t.plan_code = s.plan_code AND t.tier = s.tier AND t.month = s.month
WHEN MATCHED THEN UPDATE SET claims = s.claims, paid = s.paid
WHEN NOT MATCHED THEN INSERT VALUES (s.plan_code, s.tier, s.month, s.claims, s.paid);
""".strip()


def snowflake_ddl_is_wellformed(sql=SNOWFLAKE_DDL):
    return bool(re.search(r"CREATE TABLE", sql) and re.search(r"MERGE INTO", sql)
                and "WHEN NOT MATCHED" in sql)
