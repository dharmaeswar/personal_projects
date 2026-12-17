"""Sourcing-core checks for a retail supply-chain sourcing platform.

Added Dec 17, 2026 for the Home Depot Software Engineer II, Supply Chain
Sourcing Core (Remote) role (Req201428): the SQL a sourcing-core service
runs every day over item/supplier master data — which active items have no
usable supplier, where a single supplier is a concentration risk, which
lead times are outliers, and a per-supplier scorecard a sourcing team can
act on. All queries are plain SQL over the seeded tables in seed.py;
synthetic data only.
"""

MAX_LEAD_TIME_DAYS = 60


def unsourced_active_items(conn):
    """ACTIVE items with no ACTIVE sourcing row naming a supplier."""
    rows = conn.execute(
        """
        SELECT i.item_id FROM items i
        WHERE i.status = 'ACTIVE'
          AND NOT EXISTS (
              SELECT 1 FROM sourcing s
              WHERE s.item_id = i.item_id AND s.status = 'ACTIVE'
                AND s.supplier_id IS NOT NULL)
        ORDER BY i.item_id
        """
    ).fetchall()
    return [r[0] for r in rows]


def single_source_items(conn):
    """Items served by exactly one distinct active supplier (risk list)."""
    rows = conn.execute(
        """
        SELECT item_id, COUNT(DISTINCT supplier_id) AS suppliers
        FROM sourcing
        WHERE status = 'ACTIVE' AND supplier_id IS NOT NULL
        GROUP BY item_id
        HAVING suppliers = 1
        ORDER BY item_id
        """
    ).fetchall()
    return [r[0] for r in rows]


def lead_time_outliers(conn, max_days=MAX_LEAD_TIME_DAYS):
    """Active sourcing rows whose lead time is missing, <=0, or > max_days."""
    rows = conn.execute(
        """
        SELECT sourcing_id, item_id, lead_time_days FROM sourcing
        WHERE status = 'ACTIVE'
          AND (lead_time_days IS NULL OR lead_time_days <= 0
               OR lead_time_days > ?)
        ORDER BY sourcing_id
        """,
        (max_days,),
    ).fetchall()
    return [{"sourcing_id": r[0], "item_id": r[1], "lead_time_days": r[2]}
            for r in rows]


def supplier_scorecard(conn):
    """Per-supplier active item count and average lead time (SQL GROUP BY)."""
    rows = conn.execute(
        """
        SELECT supplier_id, supplier_name, COUNT(DISTINCT item_id),
               ROUND(AVG(lead_time_days), 1)
        FROM sourcing
        WHERE status = 'ACTIVE' AND supplier_id IS NOT NULL
          AND lead_time_days > 0
        GROUP BY supplier_id, supplier_name
        ORDER BY COUNT(DISTINCT item_id) DESC, supplier_id
        """
    ).fetchall()
    return [{"supplier_id": r[0], "supplier_name": r[1],
             "active_items": r[2], "avg_lead_time_days": r[3]} for r in rows]


def sourcing_coverage(conn):
    """Share of ACTIVE items that have at least one usable supplier."""
    total, covered = conn.execute(
        """
        SELECT COUNT(*),
               SUM(CASE WHEN EXISTS (
                   SELECT 1 FROM sourcing s
                   WHERE s.item_id = i.item_id AND s.status = 'ACTIVE'
                     AND s.supplier_id IS NOT NULL) THEN 1 ELSE 0 END)
        FROM items i WHERE i.status = 'ACTIVE'
        """
    ).fetchone()
    covered = covered or 0
    pct = round(100.0 * covered / total, 1) if total else 0.0
    return {"active_items": total, "sourced_items": covered,
            "coverage_pct": pct}


def sourcing_health_summary(conn):
    """One dict a dashboard/alert job can emit: coverage + risk counts."""
    coverage = sourcing_coverage(conn)
    return {
        **coverage,
        "unsourced_items": unsourced_active_items(conn),
        "single_source_count": len(single_source_items(conn)),
        "lead_time_outliers": lead_time_outliers(conn),
        "suppliers": len(supplier_scorecard(conn)),
    }
