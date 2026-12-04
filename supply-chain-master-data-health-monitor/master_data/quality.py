"""Data-quality rules for supply-chain master data, expressed as SQL.

Each rule is a named SQL query over the seeded SAP-style tables. A rule
passes when its query returns zero rows. Rules cover the five master-data
domains in the Pure Storage JD (item, product, bill of materials,
sourcing, logistics) plus lifecycle and integration-freshness controls.
"""

RULES = [
    {
        "id": "DQ-01",
        "domain": "item",
        "name": "Item description completeness",
        "sql": "SELECT item_id FROM items WHERE description IS NULL OR TRIM(description) = ''",
        "threshold": 0,
    },
    {
        "id": "DQ-02",
        "domain": "item",
        "name": "Item unit-of-measure completeness",
        "sql": "SELECT item_id FROM items WHERE uom IS NULL OR TRIM(uom) = ''",
        "threshold": 0,
    },
    {
        "id": "DQ-03",
        "domain": "item",
        "name": "Item plant must be a known plant",
        "sql": "SELECT item_id FROM items WHERE plant NOT IN ('PLT-SC1', 'PLT-SC2')",
        "threshold": 0,
    },
    {
        "id": "DQ-04",
        "domain": "item",
        "name": "Item lifecycle status must be released or obsolete",
        "sql": "SELECT item_id FROM items WHERE status NOT IN ('ACTIVE', 'OBSOLETE', 'PHASED_OUT')",
        "threshold": 0,
    },
    {
        "id": "DQ-05",
        "domain": "product",
        "name": "Product description completeness",
        "sql": "SELECT product_id FROM products WHERE description IS NULL OR TRIM(description) = ''",
        "threshold": 0,
    },
    {
        "id": "DQ-06",
        "domain": "product",
        "name": "Product must reference an existing item",
        "sql": (
            "SELECT product_id FROM products p "
            "WHERE NOT EXISTS (SELECT 1 FROM items i WHERE i.item_id = p.item_id)"
        ),
        "threshold": 0,
    },
    {
        "id": "DQ-07",
        "domain": "product",
        "name": "Product lifecycle status must be released or obsolete",
        "sql": "SELECT product_id FROM products WHERE status NOT IN ('ACTIVE', 'OBSOLETE', 'PHASED_OUT')",
        "threshold": 0,
    },
    {
        "id": "DQ-08",
        "domain": "bom",
        "name": "BOM component must reference an existing item",
        "sql": (
            "SELECT bom_id || '/' || component_item_id AS key FROM bom b "
            "WHERE NOT EXISTS (SELECT 1 FROM items i WHERE i.item_id = b.component_item_id)"
        ),
        "threshold": 0,
    },
    {
        "id": "DQ-09",
        "domain": "bom",
        "name": "BOM parent must reference an existing item",
        "sql": (
            "SELECT bom_id FROM bom b "
            "WHERE NOT EXISTS (SELECT 1 FROM items i WHERE i.item_id = b.parent_item_id)"
        ),
        "threshold": 0,
    },
    {
        "id": "DQ-10",
        "domain": "bom",
        "name": "BOM component quantity must be greater than zero",
        "sql": "SELECT bom_id || '/' || component_item_id AS key FROM bom WHERE quantity <= 0",
        "threshold": 0,
    },
    {
        "id": "DQ-11",
        "domain": "sourcing",
        "name": "Sourcing row must name a supplier",
        "sql": "SELECT sourcing_id FROM sourcing WHERE supplier_id IS NULL OR TRIM(supplier_id) = ''",
        "threshold": 0,
    },
    {
        "id": "DQ-12",
        "domain": "sourcing",
        "name": "Sourcing row must reference an existing item",
        "sql": (
            "SELECT sourcing_id FROM sourcing s "
            "WHERE NOT EXISTS (SELECT 1 FROM items i WHERE i.item_id = s.item_id)"
        ),
        "threshold": 0,
    },
    {
        "id": "DQ-13",
        "domain": "sourcing",
        "name": "Sourcing lead time must be positive",
        "sql": "SELECT sourcing_id FROM sourcing WHERE lead_time_days <= 0",
        "threshold": 0,
    },
    {
        "id": "DQ-14",
        "domain": "logistics",
        "name": "Logistics lane plants must be known plants",
        "sql": (
            "SELECT lane_id FROM logistics "
            "WHERE origin_plant NOT IN ('PLT-SC1', 'PLT-SC2') "
            "OR destination_plant NOT IN ('PLT-SC1', 'PLT-SC2')"
        ),
        "threshold": 0,
    },
    {
        "id": "DQ-15",
        "domain": "logistics",
        "name": "Logistics lane must reference an existing item",
        "sql": (
            "SELECT lane_id FROM logistics l "
            "WHERE NOT EXISTS (SELECT 1 FROM items i WHERE i.item_id = l.item_id)"
        ),
        "threshold": 0,
    },
    {
        "id": "DQ-16",
        "domain": "logistics",
        "name": "Logistics transit days must be positive",
        "sql": "SELECT lane_id FROM logistics WHERE transit_days <= 0",
        "threshold": 0,
    },
    {
        "id": "DQ-17",
        "domain": "item",
        "name": "Item master data must sync within 7 days",
        "sql": "SELECT item_id FROM items WHERE last_sync < date('2026-12-03', '-7 days')",
        "threshold": 0,
    },
    {
        "id": "DQ-18",
        "domain": "bom",
        "name": "BOM master data must sync within 7 days",
        "sql": "SELECT bom_id FROM bom WHERE last_sync < date('2026-12-03', '-7 days')",
        "threshold": 0,
    },
]


def run_rule(conn, rule):
    """Run one rule's SQL and return the list of offending keys."""
    rows = conn.execute(rule["sql"]).fetchall()
    return [row[0] for row in rows]


def run_all_rules(conn):
    """Run every rule; return a list of result dicts with pass/fail."""
    results = []
    for rule in RULES:
        offenders = run_rule(conn, rule)
        results.append(
            {
                "id": rule["id"],
                "domain": rule["domain"],
                "name": rule["name"],
                "offenders": offenders,
                "violation_count": len(offenders),
                "passed": len(offenders) <= rule["threshold"],
            }
        )
    return results


def quality_score(results):
    """Share of rules passing, as a percentage rounded to one decimal."""
    if not results:
        return 0.0
    passed = sum(1 for r in results if r["passed"])
    return round(100.0 * passed / len(results), 1)
