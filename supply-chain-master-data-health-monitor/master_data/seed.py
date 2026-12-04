"""Seeded SAP-style master data for the health monitor.

All data is synthetic and seeded. No real company, item, supplier, or
plant data is used. The seed deliberately plants defects so the quality
rules have real anomalies to catch: duplicate item keys, missing product
descriptions, BOM lines pointing at items that do not exist, sourcing
rows with no supplier, logistics lanes with unknown plants, stale
lifecycle statuses, and integration rows whose last sync is old.
"""

import sqlite3

SCHEMA = """
CREATE TABLE items (
    item_id TEXT PRIMARY KEY,
    description TEXT,
    uom TEXT,
    status TEXT,
    plant TEXT,
    source_system TEXT,
    last_sync TEXT
);
CREATE TABLE products (
    product_id TEXT PRIMARY KEY,
    item_id TEXT,
    family TEXT,
    description TEXT,
    status TEXT,
    source_system TEXT,
    last_sync TEXT
);
CREATE TABLE bom (
    bom_id TEXT,
    parent_item_id TEXT,
    component_item_id TEXT,
    quantity REAL,
    status TEXT,
    source_system TEXT,
    last_sync TEXT,
    PRIMARY KEY (bom_id, component_item_id)
);
CREATE TABLE sourcing (
    sourcing_id TEXT PRIMARY KEY,
    item_id TEXT,
    supplier_id TEXT,
    supplier_name TEXT,
    plant TEXT,
    lead_time_days INTEGER,
    status TEXT,
    source_system TEXT,
    last_sync TEXT
);
CREATE TABLE logistics (
    lane_id TEXT PRIMARY KEY,
    origin_plant TEXT,
    destination_plant TEXT,
    item_id TEXT,
    mode TEXT,
    transit_days INTEGER,
    status TEXT,
    source_system TEXT,
    last_sync TEXT
);
CREATE TABLE integration_log (
    log_id INTEGER PRIMARY KEY,
    source_system TEXT,
    target_domain TEXT,
    records_sent INTEGER,
    records_failed INTEGER,
    failure_reason TEXT,
    run_date TEXT
);
"""

ITEMS = [
    ("ITM-1001", "Flash array controller board", "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),
    ("ITM-1002", "NVMe drive 15TB", "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),
    ("ITM-1003", "Power supply unit 1200W", "EA", "ACTIVE", "PLT-SC2", "SAP", "2026-12-03"),
    ("ITM-1004", "Chassis rail kit", "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),
    ("ITM-1005", "Cooling fan module", "EA", "ACTIVE", "PLT-SC2", "SAP", "2026-12-03"),
    ("ITM-1006", "Network interface card 100G", "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),
    ("ITM-1007", "Memory module 128GB", "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),
    ("ITM-1008", "Firmware flash chip", "EA", "ACTIVE", "PLT-SC2", "SAP", "2026-12-03"),
    ("ITM-1009", None, "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),  # missing description
    ("ITM-1010", "Cable harness assembly", None, "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),  # missing UOM
    ("ITM-1011", "Obsolete drive tray", "EA", "OBSOLETE", "PLT-SC1", "SAP", "2026-12-03"),
    ("ITM-1012", "Legacy backplane", "EA", "PHASED_OUT", "PLT-SC2", "SAP", "2026-11-02"),  # stale sync
    ("ITM-1013", "Spare bezel panel", "EA", "ACTIVE", "PLT-XX9", "SAP", "2026-12-03"),  # unknown plant
    ("ITM-1014", "Test jig adapter", "EA", "DRAFT", "PLT-SC1", "SAP", "2026-12-03"),  # draft, not released
    ("ITM-1015", "Rack mount bracket", "EA", "ACTIVE", "PLT-SC1", "SAP", "2026-12-03"),
]

PRODUCTS = [
    ("PRD-A100", "ITM-1001", "FlashArray", "FlashArray controller", "ACTIVE", "SAP", "2026-12-03"),
    ("PRD-A200", "ITM-1002", "FlashArray", "FlashArray NVMe module", "ACTIVE", "SAP", "2026-12-03"),
    ("PRD-B100", "ITM-1006", "FlashBlade", None, "ACTIVE", "SAP", "2026-12-03"),  # missing description
    ("PRD-B200", "ITM-9999", "FlashBlade", "Blade expansion unit", "ACTIVE", "SAP", "2026-12-03"),  # orphan item
    ("PRD-C100", "ITM-1011", "Legacy", "Legacy drive tray product", "OBSOLETE", "SAP", "2026-12-03"),
    ("PRD-C200", "ITM-1014", "Legacy", "Test jig product", "DRAFT", "SAP", "2026-12-03"),
]

BOM = [
    ("BOM-01", "ITM-1001", "ITM-1002", 4, "ACTIVE", "SAP", "2026-12-03"),
    ("BOM-01", "ITM-1001", "ITM-1003", 2, "ACTIVE", "SAP", "2026-12-03"),
    ("BOM-01", "ITM-1001", "ITM-1007", 8, "ACTIVE", "SAP", "2026-12-03"),
    ("BOM-02", "ITM-1006", "ITM-1008", 1, "ACTIVE", "SAP", "2026-12-03"),
    ("BOM-02", "ITM-1006", "ITM-9998", 2, "ACTIVE", "SAP", "2026-12-03"),  # component does not exist
    ("BOM-03", "ITM-1011", "ITM-1004", 1, "OBSOLETE", "SAP", "2026-12-03"),
    ("BOM-04", "ITM-1015", "ITM-1005", 0, "ACTIVE", "SAP", "2026-12-03"),  # zero quantity
    ("BOM-04", "ITM-1015", "ITM-1010", 6, "ACTIVE", "SAP", "2026-11-01"),  # stale sync
]

SOURCING = [
    ("SRC-01", "ITM-1001", "SUP-501", "Acme Components", "PLT-SC1", 21, "ACTIVE", "SAP", "2026-12-03"),
    ("SRC-02", "ITM-1002", "SUP-502", "NorthStar Storage", "PLT-SC1", 14, "ACTIVE", "SAP", "2026-12-03"),
    ("SRC-03", "ITM-1003", "SUP-503", "VoltEdge Power", "PLT-SC2", 28, "ACTIVE", "SAP", "2026-12-03"),
    ("SRC-04", "ITM-1004", None, None, "PLT-SC1", 10, "ACTIVE", "SAP", "2026-12-03"),  # no supplier
    ("SRC-05", "ITM-1005", "SUP-505", "CoolFlow Systems", "PLT-SC2", -5, "ACTIVE", "SAP", "2026-12-03"),  # bad lead time
    ("SRC-06", "ITM-9997", "SUP-506", "Ghost Parts Co", "PLT-SC1", 7, "ACTIVE", "SAP", "2026-12-03"),  # orphan item
    ("SRC-07", "ITM-1007", "SUP-507", "MemoryWorks", "PLT-SC1", 12, "DRAFT", "SAP", "2026-12-03"),
]

LOGISTICS = [
    ("LAN-01", "PLT-SC1", "PLT-SC2", "ITM-1001", "TRUCK", 2, "ACTIVE", "SAP", "2026-12-03"),
    ("LAN-02", "PLT-SC2", "PLT-SC1", "ITM-1003", "TRUCK", 1, "ACTIVE", "SAP", "2026-12-03"),
    ("LAN-03", "PLT-SC1", "PLT-XX9", "ITM-1005", "AIR", 1, "ACTIVE", "SAP", "2026-12-03"),  # unknown dest plant
    ("LAN-04", "PLT-SC1", "PLT-SC2", "ITM-9996", "TRUCK", 3, "ACTIVE", "SAP", "2026-12-03"),  # orphan item
    ("LAN-05", "PLT-SC2", "PLT-SC1", "ITM-1007", "RAIL", 0, "ACTIVE", "SAP", "2026-12-03"),  # zero transit days
    ("LAN-06", "PLT-SC1", "PLT-SC2", "ITM-1012", "TRUCK", 2, "ACTIVE", "SAP", "2026-11-02"),  # stale sync
]

INTEGRATION = [
    (1, "SAP", "item", 1500, 0, None, "2026-12-03"),
    (2, "SAP", "product", 420, 3, "missing item reference", "2026-12-03"),
    (3, "SAP", "bom", 380, 1, "component item not found", "2026-12-03"),
    (4, "SAP", "sourcing", 260, 2, "supplier master missing", "2026-12-03"),
    (5, "SAP", "logistics", 190, 1, "unknown plant code", "2026-12-03"),
    (6, "SAP", "item", 1480, 12, "stale snapshot load", "2026-12-02"),
]


def build_db(path=":memory:"):
    """Create the seeded master-data database and return the connection."""
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO items VALUES (?,?,?,?,?,?,?)", ITEMS)
    conn.executemany("INSERT INTO products VALUES (?,?,?,?,?,?,?)", PRODUCTS)
    conn.executemany("INSERT INTO bom VALUES (?,?,?,?,?,?,?)", BOM)
    conn.executemany("INSERT INTO sourcing VALUES (?,?,?,?,?,?,?,?,?)", SOURCING)
    conn.executemany("INSERT INTO logistics VALUES (?,?,?,?,?,?,?,?,?)", LOGISTICS)
    conn.executemany("INSERT INTO integration_log VALUES (?,?,?,?,?,?,?)", INTEGRATION)
    conn.commit()
    return conn
