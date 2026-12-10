"""Actuarial/underwriting pricing-support toolkit (added Dec 2026).

Tools an actuarial team runs around pricing and forecasting, not the
pricing analysis itself: SQL transform/validation of exposure and
claim extracts, loss-trend forecasting, indicated rate change, and
Excel-ready export rows plus a generated VBA refresh macro. All data
synthetic; standard library only.
"""
import csv, io, math, sqlite3

def load_extract(rows):
    """Load policy-month rows into SQLite; return (conn, rejected)."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE extract (segment TEXT, month TEXT, "
                 "exposure REAL, premium REAL, claims REAL)")
    rejected = []
    for r in rows:
        if r["exposure"] <= 0 or r["premium"] < 0 or r["claims"] < 0:
            rejected.append((r, "non-positive exposure or negative amount"))
            continue
        conn.execute("INSERT INTO extract VALUES (?,?,?,?,?)",
                     (r["segment"], r["month"], r["exposure"],
                      r["premium"], r["claims"]))
    return conn, rejected

def segment_summary(conn):
    """SQL transform: loss ratio and loss cost by segment."""
    q = """SELECT segment, SUM(exposure), SUM(premium), SUM(claims),
           SUM(claims)/SUM(premium), SUM(claims)/SUM(exposure)
           FROM extract GROUP BY segment ORDER BY segment"""
    return [{"segment": s, "exposure": e, "premium": pr, "claims": cl,
             "loss_ratio": lr, "loss_cost": lc}
            for s, e, pr, cl, lr, lc in conn.execute(q)]

def validate_extract(conn, max_loss_ratio=1.5):
    """Validation checks; returns named findings, empty means clean."""
    findings = []
    for row in segment_summary(conn):
        if row["loss_ratio"] > max_loss_ratio:
            findings.append(f"{row['segment']}: loss ratio "
                            f"{row['loss_ratio']:.2f} above {max_loss_ratio}")
        if row["premium"] == 0 and row["claims"] > 0:
            findings.append(f"{row['segment']}: claims with no premium")
    dup = conn.execute("SELECT segment, month, COUNT(*) c FROM extract "
                       "GROUP BY segment, month HAVING c > 1").fetchall()
    findings += [f"{s} {m}: {c} duplicate extract rows" for s, m, c in dup]
    return findings

def trend_forecast(monthly_loss_costs, months_ahead=12):
    """Log-linear trend fit; returns (annual trend %, forecast list)."""
    n = len(monthly_loss_costs)
    xs = list(range(n)); ys = [math.log(v) for v in monthly_loss_costs]
    mx, my = sum(xs)/n, sum(ys)/n
    slope = sum((x-mx)*(y-my) for x, y in zip(xs, ys)) / sum((x-mx)**2 for x in xs)
    intercept = my - slope*mx
    forecast = [math.exp(intercept + slope*(n+i)) for i in range(months_ahead)]
    return (math.exp(slope*12) - 1) * 100, forecast

def indicated_rate_change(loss_ratio, target_loss_ratio, trend_pct,
                          months_to_effective=12):
    """Rate indication: trended loss ratio vs target, as a percent."""
    trended = loss_ratio * (1 + trend_pct/100) ** (months_to_effective/12)
    return (trended / target_loss_ratio - 1) * 100

def excel_export_csv(summary_rows):
    """Excel-ready CSV text an analyst can open and pivot directly."""
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["segment","exposure","premium","claims","loss_ratio","loss_cost"])
    for r in summary_rows:
        w.writerow([r["segment"], round(r["exposure"],2), round(r["premium"],2),
                    round(r["claims"],2), round(r["loss_ratio"],4),
                    round(r["loss_cost"],2)])
    return buf.getvalue()

def vba_refresh_macro(sheet="Pricing", source="extract.csv"):
    """Generated VBA macro that refreshes the pricing sheet from CSV."""
    return (f'Sub Refresh{sheet}()\n'
            f'    Dim ws As Worksheet: Set ws = ThisWorkbook.Sheets("{sheet}")\n'
            f'    ws.Cells.Clear\n'
            f'    With ws.QueryTables.Add(Connection:="TEXT;" & ThisWorkbook.Path & "\\{source}", Destination:=ws.Range("A1"))\n'
            f'        .TextFileParseType = xlDelimited: .TextFileCommaDelimiter = True\n'
            f'        .Refresh BackgroundQuery:=False\n    End With\n'
            f'    ws.Columns.AutoFit\nEnd Sub\n')
