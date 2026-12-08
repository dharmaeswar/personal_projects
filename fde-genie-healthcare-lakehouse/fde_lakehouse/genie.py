"""Databricks Genie-style semantic layer + natural-language querying.

Production equivalent: a Genie space over governed gold datasets — a
semantic layer of curated metrics and joins, where a business question
is translated to SQL over trusted tables and the answer cites its source
rows. The local stand-in implements the same contract deterministically:
a fixed, documented question set maps to query templates over the gold
tables; every number in an answer is checked against the query result
(groundedness). A question outside the set is refused, never guessed.
"""

import re

# Governed metric definitions: name -> (description, gold table, column)
METRICS = {
    "total_commission": ("Sum of commission_amount", "by_month", "total_commission"),
    "total_premium": ("Sum of premium", "by_broker", "total_premium"),
    "attainment": ("Actual / target premium", "by_region", "attainment"),
}

# question key -> (template, answer builder). Templates name the gold
# table and the aggregation; the builder formats the answer from rows.
QUESTIONS = {
    "total commission by month": ("by_month", "total_commission"),
    "total commission by broker": ("by_broker", "total_commission"),
    "premium attainment by region": ("by_region", "attainment"),
    "total premium by broker": ("by_broker", "total_premium"),
}


def _numbers(text):
    # Numbers only when not part of an alphanumeric token (B003 is an ID,
    # not a number).
    return re.findall(r"(?<![A-Za-z0-9])-?\d[\d,]*\.?\d*(?![A-Za-z0-9])", text)


def answer_question(question, gold):
    """Answer one governed question. Returns dict with sql, rows, answer,
    grounded (bool). Unknown questions are refused, not answered."""
    key = question.strip().lower()
    if key not in QUESTIONS:
        return {"question": question, "refused": True,
                "answer": "Out of scope for the governed semantic layer.",
                "sql": None, "rows": [], "grounded": False}
    table, column = QUESTIONS[key]
    rows = gold[table]
    sql = f"SELECT * FROM gold.{table} ORDER BY 1  -- metric: {column}"
    if table == "by_month":
        total = round(sum(r[column] for r in rows), 2)
        answer = (f"Total commission across {len(rows)} months is "
                  f"${total:,.2f}.")
    elif table == "by_broker":
        total = round(sum(r[column] for r in rows), 2)
        top = max(rows, key=lambda r: r[column])
        unit = "$" if column == "total_commission" or column == "total_premium" else ""
        label = "commission" if column == "total_commission" else "premium"
        answer = (f"Total {label} across "
                  f"{len(rows)} brokers is {unit}{total:,.2f}. "
                  f"Top broker {top['broker_id']} at "
                  f"{unit}{top[column]:,.2f}.")
    else:  # by_region attainment
        worst = min(rows, key=lambda r: r[column])
        best = max(rows, key=lambda r: r[column])
        answer = (f"Premium attainment ranges from {worst[column]:.4f} "
                  f"({worst['region']}) to {best[column]:.4f} "
                  f"({best['region']}) across {len(rows)} regions.")
    grounded = _check_grounded(answer, rows)
    return {"question": question, "refused": False, "answer": answer,
            "sql": sql, "rows": rows, "grounded": grounded}


def _check_grounded(answer, rows):
    """Every number in the answer must appear in the source rows (as a
    formatted value, a column total, or a row count)."""
    nums = _numbers(answer)
    if not nums:
        return False
    parts = []
    for r in rows:
        for v in r.values():
            if isinstance(v, (int, float)):
                parts.append(f"{v:,.2f} {v:.4f} {v}")
    for key in rows[0]:
        vals = [r[key] for r in rows if isinstance(r[key], (int, float))]
        if vals:
            total = sum(vals)
            parts.append(f"{total:,.2f} {total:.4f} {total}")
    haystack = " ".join(parts) + f" {len(rows)}"
    for n in nums:
        if n not in haystack and n.replace(",", "") not in haystack.replace(",", ""):
            return False
    return True


def run_eval(gold, questions=None):
    """Run the governed eval set; return per-question results + summary."""
    qs = questions or list(QUESTIONS)
    results = [answer_question(q, gold) for q in qs]
    answered = [r for r in results if not r["refused"]]
    grounded = [r for r in answered if r["grounded"]]
    return {"results": results,
            "summary": {"asked": len(results), "answered": len(answered),
                        "grounded": len(grounded),
                        "accuracy": round(len(grounded) / len(results), 4)
                        if results else 0.0}}
