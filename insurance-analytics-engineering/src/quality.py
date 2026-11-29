"""dbt-style data tests, declared in models/schema.yml.

Generic tests: unique, not_null, accepted_values, relationships,
non_negative, range_0_1. Singular tests (custom SQL): premiums billed
after a policy lapsed, and claims filed before the policy was issued.
A failing test is a result, never an exception: the run report lists
every failure and the rows it caught, and marts are built from clean
rows only.
"""


def _count(conn, sql):
    return conn.execute(sql).fetchone()[0]


def run_generic_test(conn, model, column, test, spec):
    if test == "unique":
        bad = _count(conn, f"""
            SELECT COUNT(*) FROM (
                SELECT "{column}" FROM "{model}"
                WHERE "{column}" IS NOT NULL
                GROUP BY "{column}" HAVING COUNT(*) > 1)""")
        return bad, f"{bad} duplicate {column} values"
    if test == "not_null":
        bad = _count(conn, f"""
            SELECT COUNT(*) FROM "{model}" WHERE "{column}" IS NULL""")
        return bad, f"{bad} null {column} values"
    if test == "accepted_values":
        allowed = ", ".join(f"'{v}'" for v in spec.get("accepted_values", []))
        bad = _count(conn, f"""
            SELECT COUNT(*) FROM "{model}"
            WHERE "{column}" NOT IN ({allowed})""")
        return bad, f"{bad} {column} values outside {spec.get('accepted_values')}"
    if test == "relationships":
        target = spec["relationships_to"]
        field = spec["relationships_field"]
        bad = _count(conn, f"""
            SELECT COUNT(*) FROM "{model}" m
            WHERE m."{column}" IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM "{target}" t WHERE t."{field}" = m."{column}")""")
        return bad, f"{bad} {column} values with no {target}.{field}"
    if test == "non_negative":
        bad = _count(conn, f"""
            SELECT COUNT(*) FROM "{model}" WHERE "{column}" < 0""")
        return bad, f"{bad} negative {column} values"
    if test == "range_0_1":
        bad = _count(conn, f"""
            SELECT COUNT(*) FROM "{model}"
            WHERE "{column}" IS NOT NULL
              AND ("{column}" < 0 OR "{column}" > 1)""")
        return bad, f"{bad} {column} values outside [0, 1]"
    raise ValueError(f"unknown test: {test}")


def run_singular_tests(conn):
    """Custom business-rule tests that no generic test covers."""
    out = []
    bad = _count(conn, """
        SELECT COUNT(*) FROM stg_premiums p
        JOIN stg_policies pol ON pol.policy_id = p.policy_id
        WHERE pol.status IN ('lapsed', 'surrendered')
          AND p.due_date > pol.status_date""")
    out.append({"model": "stg_premiums", "column": "due_date",
                "test": "premium_after_lapse",
                "status": "PASS" if bad == 0 else "FAIL",
                "failures": bad,
                "detail": f"{bad} premiums billed after lapse/surrender"})
    bad = _count(conn, """
        SELECT COUNT(*) FROM stg_claims c
        JOIN stg_policies pol ON pol.policy_id = c.policy_id
        WHERE c.filed_date < pol.issue_date""")
    out.append({"model": "stg_claims", "column": "filed_date",
                "test": "claim_before_issue",
                "status": "PASS" if bad == 0 else "FAIL",
                "failures": bad,
                "detail": f"{bad} claims filed before the policy was issued"})
    return out


def run_tests(conn, schema):
    results = []
    for model in schema.get("models", []):
        name = model["name"]
        for col in model.get("columns", []):
            for test in col.get("tests", []):
                bad, detail = run_generic_test(conn, name, col["name"],
                                               test, col)
                results.append({
                    "model": name, "column": col["name"], "test": test,
                    "status": "PASS" if bad == 0 else "FAIL",
                    "failures": bad, "detail": detail,
                })
    results.extend(run_singular_tests(conn))
    return results


def quarantine_counts(conn, test_results):
    """Rows each failing test caught, grouped by model — the quarantine."""
    out = {}
    for r in test_results:
        if r["status"] == "FAIL":
            out.setdefault(r["model"], 0)
            out[r["model"]] += r["failures"]
    return out
