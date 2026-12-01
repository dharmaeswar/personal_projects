"""EDI 852 / 867 supplier sales and inventory reporting.

A supplier-data module for a healthcare distributor's Sourcing Solutions
team: it ingests supplier EDI 852 (Product Activity Data) and EDI 867
(Product Transfer and Resale Report) transmissions, validates them,
reconciles supplier-reported sales and inventory against internal records,
and builds a per-supplier scorecard.

All data is synthetic and seeded for demonstration. No real supplier,
product, or sales data is involved, and no real EDI transmission is read:
the parser handles a simplified segment format (``*`` element separator,
``~`` segment terminator) that mirrors the real 852/867 structure so the
validation and reconciliation logic can be tested end to end.

Real 852/867 structure mirrored here
------------------------------------
- 852 (Product Activity Data): BPT (beginning segment, reporting date),
  LIN (item identification, product code), QTY (quantities sold / on hand),
  DTM (reporting period dates).
- 867 (Product Transfer and Resale Report): BPT, LIN, QTY (transferred /
  resold quantities), DTM, N1 (party identification, reseller).
"""

# Seeded internal on-hand inventory for the healthcare products this
# module reconciles against: product code, distribution center, on-hand
# units, average daily demand, unit cost in dollars. Synthetic.
INTERNAL_INVENTORY = [
    {"product": "MED-GLOVE-NIT-100", "dc": "DC-COLUMBUS", "on_hand": 48000, "daily_demand": 1600, "unit_cost": 0.12},
    {"product": "MED-GLOVE-NIT-100", "dc": "DC-DALLAS", "on_hand": 12000, "daily_demand": 1400, "unit_cost": 0.12},
    {"product": "MED-SYRINGE-5ML", "dc": "DC-COLUMBUS", "on_hand": 9500, "daily_demand": 420, "unit_cost": 0.38},
    {"product": "MED-SYRINGE-5ML", "dc": "DC-DALLAS", "on_hand": 0, "daily_demand": 380, "unit_cost": 0.38},
    {"product": "MED-GAUZE-4X4", "dc": "DC-COLUMBUS", "on_hand": 22000, "daily_demand": 900, "unit_cost": 0.09},
    {"product": "MED-GAUZE-4X4", "dc": "DC-DALLAS", "on_hand": 18000, "daily_demand": 750, "unit_cost": 0.09},
]

# Seeded supplier catalogue: supplier id -> products they report on.
SUPPLIERS = {
    "SUP-MEDLINE-01": ["MED-GLOVE-NIT-100", "MED-GAUZE-4X4"],
    "SUP-BD-02": ["MED-SYRINGE-5ML"],
}

# A supplier transmission is fresh if its reporting date is within this
# many days of the latest reporting date seen across transmissions.
STALE_DAYS = 30
# A supplier-reported on-hand figure is flagged when it differs from the
# internal record by more than this share.
VARIANCE_THRESHOLD = 0.10


def parse_segments(text):
    """Split simplified EDI text into segments: lists of elements.

    Segments are separated by ``~`` and elements by ``*``. Blank segments
    and the ISA/GS envelopes are skipped; the rest are returned in order.
    """
    segments = []
    for raw in text.split("~"):
        raw = raw.strip()
        if not raw:
            continue
        elements = [e.strip() for e in raw.split("*")]
        if elements[0] in ("ISA", "GS", "GE", "IEA"):
            continue
        segments.append(elements)
    return segments


def parse_852(text):
    """Parse an EDI 852 transmission into activity records.

    Returns a list of dicts: supplier, control_number, report_date
    (YYYYMMDD), product, dc, qty_sold, qty_on_hand. A LIN segment opens a
    new product line; QTY segments with qualifier QA (sold) and QH
    (on hand) attach to it. Malformed lines are recorded as issues on the
    record instead of raising.
    """
    records = []
    current = None
    supplier = None
    control_number = None
    report_date = None
    tx_index = -1
    for seg in parse_segments(text):
        tag = seg[0]
        if tag == "ST" and len(seg) >= 3:
            control_number = seg[2]
            tx_index += 1
        elif tag == "N1" and len(seg) >= 3 and seg[1] == "SU":
            supplier = seg[2]
        elif tag == "BPT" and len(seg) >= 3:
            report_date = seg[2]
        elif tag == "LIN" and len(seg) >= 2:
            current = {
                "supplier": supplier,
                "control_number": control_number,
                "transmission": tx_index,
                "report_date": report_date,
                "product": seg[1],
                "dc": None,
                "qty_sold": None,
                "qty_on_hand": None,
                "issues": [],
            }
            records.append(current)
        elif tag == "QTY" and current is not None and len(seg) >= 3:
            try:
                qty = int(seg[2])
            except ValueError:
                current["issues"].append(f"non-numeric quantity {seg[2]!r}")
                continue
            if seg[1] == "QA":
                current["qty_sold"] = qty
            elif seg[1] == "QH":
                current["qty_on_hand"] = qty
            else:
                current["issues"].append(f"unknown quantity qualifier {seg[1]!r}")
        elif tag == "DTM" and current is not None and len(seg) >= 2:
            current["dc"] = seg[1]
    return records


def parse_867(text):
    """Parse an EDI 867 transmission into transfer/resale records.

    Returns a list of dicts: supplier, control_number, report_date,
    product, reseller, qty_transferred, qty_resold. LIN opens a product
    line; QTY qualifier QT is transferred, QR is resold; N1 with qualifier
    RE names the reseller.
    """
    records = []
    current = None
    supplier = None
    control_number = None
    report_date = None
    for seg in parse_segments(text):
        tag = seg[0]
        if tag == "ST" and len(seg) >= 3:
            control_number = seg[2]
        elif tag == "N1" and len(seg) >= 3 and seg[1] == "SU":
            supplier = seg[2]
        elif tag == "N1" and len(seg) >= 3 and seg[1] == "RE" and current is not None:
            current["reseller"] = seg[2]
        elif tag == "BPT" and len(seg) >= 3:
            report_date = seg[2]
        elif tag == "LIN" and len(seg) >= 2:
            current = {
                "supplier": supplier,
                "control_number": control_number,
                "report_date": report_date,
                "product": seg[1],
                "reseller": None,
                "qty_transferred": None,
                "qty_resold": None,
                "issues": [],
            }
            records.append(current)
        elif tag == "QTY" and current is not None and len(seg) >= 3:
            try:
                qty = int(seg[2])
            except ValueError:
                current["issues"].append(f"non-numeric quantity {seg[2]!r}")
                continue
            if seg[1] == "QT":
                current["qty_transferred"] = qty
            elif seg[1] == "QR":
                current["qty_resold"] = qty
            else:
                current["issues"].append(f"unknown quantity qualifier {seg[1]!r}")
    return records


def validate_852(records, latest_report_date=None):
    """Data-quality checks over parsed 852 records.

    Returns a list of issue dicts: {code, severity, message}. Checks:
    duplicate control numbers, unknown products, missing quantities,
    negative quantities, stale reporting dates, and products a supplier
    is not registered to report on.
    """
    issues = []
    seen_controls = {}
    for rec in records:
        for problem in rec.get("issues", []):
            issues.append({"code": "PARSE", "severity": "error",
                           "message": f"{rec['product']}: {problem}"})
        ctrl = rec.get("control_number")
        if ctrl is not None:
            # A control number belongs to one transaction set (ST...SE);
            # several LIN lines inside it legitimately share it. Only a
            # second transaction set reusing the number is a duplicate.
            prior_tx = seen_controls.get(ctrl)
            if prior_tx is not None and prior_tx != rec.get("transmission"):
                issues.append({"code": "DUPLICATE_CONTROL", "severity": "error",
                               "message": f"control number {ctrl} reported twice "
                                          f"({seen_controls[ctrl]} and {rec['product']})"})
            elif prior_tx is None:
                seen_controls[ctrl] = rec.get("transmission")
        known = {row["product"] for row in INTERNAL_INVENTORY}
        if rec["product"] not in known:
            issues.append({"code": "UNKNOWN_PRODUCT", "severity": "error",
                           "message": f"product {rec['product']} is not in the internal catalogue"})
        if rec.get("qty_sold") is None:
            issues.append({"code": "MISSING_QTY_SOLD", "severity": "error",
                           "message": f"{rec['product']}: quantity sold (QA) is missing"})
        if rec.get("qty_on_hand") is None:
            issues.append({"code": "MISSING_QTY_ON_HAND", "severity": "error",
                           "message": f"{rec['product']}: quantity on hand (QH) is missing"})
        for field in ("qty_sold", "qty_on_hand"):
            value = rec.get(field)
            if value is not None and value < 0:
                issues.append({"code": "NEGATIVE_QTY", "severity": "error",
                               "message": f"{rec['product']}: {field} is negative ({value})"})
        supplier = rec.get("supplier")
        if supplier in SUPPLIERS and rec["product"] not in SUPPLIERS[supplier]:
            issues.append({"code": "UNREGISTERED_PRODUCT", "severity": "warning",
                           "message": f"supplier {supplier} is not registered to report "
                                      f"on {rec['product']}"})
        if latest_report_date and rec.get("report_date"):
            try:
                from datetime import date as _date
                latest = _date(int(latest_report_date[:4]), int(latest_report_date[4:6]),
                               int(latest_report_date[6:8]))
                reported = _date(int(rec["report_date"][:4]), int(rec["report_date"][4:6]),
                                 int(rec["report_date"][6:8]))
                if (latest - reported).days > STALE_DAYS:
                    issues.append({"code": "STALE_REPORT", "severity": "warning",
                                   "message": f"{rec['product']}: report date "
                                              f"{rec['report_date']} is more than "
                                              f"{STALE_DAYS} days old"})
            except (ValueError, IndexError):
                issues.append({"code": "BAD_DATE", "severity": "error",
                               "message": f"{rec['product']}: report date "
                                          f"{rec['report_date']!r} is not YYYYMMDD"})
    return issues


def reconcile_852(records):
    """Reconcile supplier-reported on-hand against internal records.

    Returns one row per record with a matching internal row: supplier,
    product, dc, reported_on_hand, internal_on_hand, variance (share),
    and a flag when the absolute variance exceeds VARIANCE_THRESHOLD.
    Records with no internal match or no reported quantity are skipped
    with a note in the ``note`` field instead of raising.
    """
    rows = []
    for rec in records:
        internal = next(
            (r for r in INTERNAL_INVENTORY
             if r["product"] == rec["product"] and r["dc"] == rec.get("dc")),
            None,
        )
        if internal is None:
            rows.append({**rec, "variance": None, "flagged": False,
                         "note": "no internal record for this product/DC"})
            continue
        reported = rec.get("qty_on_hand")
        if reported is None:
            rows.append({**rec, "variance": None, "flagged": False,
                         "note": "no reported on-hand quantity to reconcile"})
            continue
        base = internal["on_hand"]
        variance = (reported - base) / base if base else (0.0 if reported == 0 else float("inf"))
        rows.append({
            **rec,
            "internal_on_hand": base,
            "variance": round(variance, 4),
            "flagged": abs(variance) > VARIANCE_THRESHOLD,
            "note": "",
        })
    return rows


def supplier_scorecard(records_852, records_867):
    """Per-supplier scorecard from 852 sales/inventory and 867 resales.

    Returns one row per supplier: units sold, units resold, reported
    on-hand units, weeks of supply (on-hand / weekly demand, from the
    internal demand of the supplier's products), and the count of
    reconciliation flags. Suppliers with no usable records are omitted.
    """
    totals = {}
    for rec in records_852:
        supplier = rec.get("supplier") or "UNKNOWN"
        slot = totals.setdefault(supplier, {"units_sold": 0, "on_hand": 0, "flags": 0})
        if rec.get("qty_sold"):
            slot["units_sold"] += rec["qty_sold"]
        if rec.get("qty_on_hand"):
            slot["on_hand"] += rec["qty_on_hand"]
    for row in reconcile_852(records_852):
        if row.get("flagged"):
            totals.setdefault(row.get("supplier") or "UNKNOWN",
                              {"units_sold": 0, "on_hand": 0, "flags": 0})["flags"] += 1
    resold = {}
    for rec in records_867:
        supplier = rec.get("supplier") or "UNKNOWN"
        if rec.get("qty_resold"):
            resold[supplier] = resold.get(supplier, 0) + rec["qty_resold"]
    cards = []
    for supplier, slot in sorted(totals.items()):
        weekly_demand = sum(
            r["daily_demand"] * 7
            for r in INTERNAL_INVENTORY
            if r["product"] in SUPPLIERS.get(supplier, [])
        )
        weeks = round(slot["on_hand"] / weekly_demand, 1) if weekly_demand else None
        cards.append({
            "supplier": supplier,
            "units_sold": slot["units_sold"],
            "units_resold": resold.get(supplier, 0),
            "reported_on_hand": slot["on_hand"],
            "weeks_of_supply": weeks,
            "reconciliation_flags": slot["flags"],
        })
    return cards


# Seeded demo transmissions (synthetic suppliers, products, quantities).
DEMO_852 = """ISA*00*          *00*          *ZZ*SUPPLIER       *ZZ*DISTRIBUTOR   *261120*1200*U*00401*000000001*0*P*>~
ST*852*0001~
N1*SU*SUP-MEDLINE-01~
BPT*00*20261120~
LIN*MED-GLOVE-NIT-100*UP*012345678905~
DTM*DC-COLUMBUS~
QTY*QA*11200~
QTY*QH*48000~
LIN*MED-GAUZE-4X4*UP*012345678912~
DTM*DC-COLUMBUS~
QTY*QA*6300~
QTY*QH*22000~
SE*12*0001~"""

DEMO_867 = """ISA*00*          *00*          *ZZ*SUPPLIER       *ZZ*DISTRIBUTOR   *261120*1200*U*00401*000000002*0*P*>~
ST*867*0002~
N1*SU*SUP-MEDLINE-01~
BPT*00*20261120~
LIN*MED-GLOVE-NIT-100*UP*012345678905~
N1*RE*RESELLER-HEALTH-77~
QTY*QT*5000~
QTY*QR*4800~
SE*9*0002~"""


def demo_report():
    """Parse the seeded transmissions and return the full reporting pack."""
    records_852 = parse_852(DEMO_852)
    records_867 = parse_867(DEMO_867)
    latest = max((r["report_date"] for r in records_852 if r.get("report_date")), default=None)
    return {
        "records_852": records_852,
        "records_867": records_867,
        "issues": validate_852(records_852, latest_report_date=latest),
        "reconciliation": reconcile_852(records_852),
        "scorecard": supplier_scorecard(records_852, records_867),
    }
