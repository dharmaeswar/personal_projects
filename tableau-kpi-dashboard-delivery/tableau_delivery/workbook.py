"""Tableau-style workbook spec: sheets, KPIs, filters, validation.

A workbook is a JSON document in Tableau's shape: one data source
(the claims mart), calculated fields, sheets (KPI tiles, bars, lines,
tables) and dashboards that lay sheets out. `validate_workbook`
checks every referenced field, measure and filter against the data
source before anything is published, so a broken workbook never
reaches the Server step.
"""

DATA_SOURCE_FIELDS = {
    "member_id", "product_line", "channel", "enroll_month", "state",
    "claim_id", "month", "claim_type", "paid_amount", "status",
    "service_days", "target_pmpm",
}

SHEET_TYPES = {"kpi_tile", "bar", "line", "table"}


def build_workbook(kpis_by_product, kpis_by_channel, trend):
    """Build the workbook spec from the computed KPI rows."""
    top_line = kpis_by_product[0]["product_line"] if kpis_by_product else None
    return {
        "workbook": "Health Plan Product KPIs",
        "version": "1.0",
        "data_source": {
            "name": "claims_mart",
            "connection": "sqlite:claims_mart.db (stand-in for the "
                          "enterprise warehouse)",
            "tables": ["members", "claims", "pmpm_targets"],
            "fields": sorted(DATA_SOURCE_FIELDS),
        },
        "calculated_fields": [
            {"name": "PMPM",
             "formula": "SUM([paid_amount]) / COUNTD([member_id])"},
            {"name": "Denial Rate",
             "formula": "SUM(IF [status] = 'denied' THEN 1 ELSE 0 END)"
                        " / COUNT([claim_id])"},
            {"name": "MoM PMPM Change",
             "formula": "(LOOKUP([PMPM], 0) - LOOKUP([PMPM], -1))"
                        " / ABS(LOOKUP([PMPM], -1))"},
            {"name": "Variance vs Target",
             "formula": "([PMPM] - [target_pmpm]) / [target_pmpm]"},
        ],
        "sheets": [
            {"name": "PMPM by Product Line", "type": "bar",
             "measures": ["PMPM"], "dimensions": ["product_line"],
             "filters": [{"field": "status", "values": ["paid"]}]},
            {"name": "PMPM Trend", "type": "line",
             "measures": ["PMPM"], "dimensions": ["month"],
             "filters": []},
            {"name": "Denial Rate by Channel", "type": "bar",
             "measures": ["Denial Rate"], "dimensions": ["channel"],
             "filters": []},
            {"name": "Top Product Line", "type": "kpi_tile",
             "measures": ["PMPM"], "dimensions": ["product_line"],
             "filters": [{"field": "product_line",
                          "values": [top_line] if top_line else []}]},
            {"name": "KPI Detail Table", "type": "table",
             "measures": ["PMPM", "Denial Rate"],
             "dimensions": ["product_line", "month"],
             "filters": [{"field": "status", "values": ["paid"]}]},
        ],
        "dashboards": [
            {"name": "Product Performance Overview",
             "sheets": ["PMPM by Product Line", "PMPM Trend",
                        "Top Product Line"],
             "layout": "3 tiles, KPI tile on top"},
            {"name": "Operations Detail",
             "sheets": ["Denial Rate by Channel", "KPI Detail Table"],
             "layout": "2 tiles, side by side"},
        ],
        "parameters": [
            {"name": "Report Month", "type": "string",
             "current_value": trend[-1]["month"] if trend else None},
        ],
    }


def validate_workbook(spec):
    """Return a list of validation errors (empty means valid)."""
    errors = []
    fields = set(spec.get("data_source", {}).get("fields", []))
    calc_names = {c["name"] for c in spec.get("calculated_fields", [])}
    known = fields | calc_names
    sheet_names = set()
    for sheet in spec.get("sheets", []):
        sheet_names.add(sheet.get("name", ""))
        if sheet.get("type") not in SHEET_TYPES:
            errors.append(f"sheet {sheet.get('name')}: unknown type "
                          f"{sheet.get('type')!r}")
        if not sheet.get("measures"):
            errors.append(f"sheet {sheet.get('name')}: no measures")
        for m in sheet.get("measures", []):
            if m not in known:
                errors.append(f"sheet {sheet.get('name')}: unknown measure {m!r}")
        for d in sheet.get("dimensions", []):
            if d not in known:
                errors.append(f"sheet {sheet.get('name')}: unknown dimension {d!r}")
        for f in sheet.get("filters", []):
            if f.get("field") not in fields:
                errors.append(f"sheet {sheet.get('name')}: filter on unknown "
                              f"field {f.get('field')!r}")
            if not f.get("values"):
                errors.append(f"sheet {sheet.get('name')}: filter "
                              f"{f.get('field')!r} has no values")
    for dash in spec.get("dashboards", []):
        for name in dash.get("sheets", []):
            if name not in sheet_names:
                errors.append(f"dashboard {dash.get('name')}: missing sheet {name!r}")
    return errors
