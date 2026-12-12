"""Interchange compliance monitoring (added Dec 12, 2026).

Role project update for the Visa Pricing Analyst, Global Interchange
Compliance role (REF091502W, Foster City CA): the monitoring work of
confirming interchange is assessed and processed correctly.

Given a published interchange schedule (rate in bps plus a per-item fee,
by program / merchant category) and a batch of assessed transactions,
this module:
  1. recomputes the expected interchange for every transaction and flags
     assessments that differ from schedule beyond a tolerance, in dollars
     and in effective bps;
  2. monitors key drivers per client and program — volume, assessed vs
     expected interchange, effective rate, exception rate — and flags
     effective-rate drift against a baseline period;
  3. aggregates the batch in SQLite with SQL (the large-dataset query
     shape) and reconciles SQL totals against the Python totals;
  4. builds a remediation / claims queue: flagged items grouped by client
     and root-cause code, ranked by dollar impact, with the net amount
     owed to or by each client (rebalance direction).

All data is synthetic and seeded. Rates here are invented examples, not
any network's real interchange schedule, and nothing claims affiliation
with Visa or any other network.
"""
import sqlite3
import statistics
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class InterchangeRate:
    """One schedule line: bps of amount plus a fixed per-item fee."""
    program: str            # e.g. "consumer_credit", "debit_regulated"
    category: str           # merchant category, e.g. "retail", "travel"
    bps: Decimal
    per_item: Decimal = Decimal("0")

    def __post_init__(self):
        if self.bps < 0 or self.per_item < 0:
            raise ValueError("interchange rate must not be negative")

    def expected(self, amount: Decimal) -> Decimal:
        return _money(Decimal(str(amount)) * self.bps / Decimal(10_000)
                      + self.per_item)


@dataclass(frozen=True)
class AssessedTxn:
    txn_id: str
    client: str
    program: str
    category: str
    amount: Decimal
    assessed: Decimal       # interchange actually assessed, dollars
    month: str              # YYYY-MM

    def __post_init__(self):
        if self.amount <= 0:
            raise ValueError("transaction amount must be positive")
        if self.assessed < 0:
            raise ValueError("assessed interchange must not be negative")


@dataclass(frozen=True)
class Exception_:
    txn_id: str
    client: str
    program: str
    category: str
    month: str
    amount: Decimal
    expected: Decimal
    assessed: Decimal
    variance: Decimal       # assessed - expected (positive = over-assessed)
    variance_bps: Decimal   # variance as bps of amount
    cause: str              # root-cause code, see classify()


def classify(variance: Decimal, amount: Decimal) -> str:
    """Root-cause code for an out-of-tolerance assessment."""
    if variance == 0:
        return "on_schedule"
    bps = abs(variance) / amount * Decimal(10_000)
    if variance > 0 and bps >= Decimal("25"):
        return "rate_table_mismatch"      # assessed at a higher program rate
    if variance > 0:
        return "over_assessment"
    if bps >= Decimal("25"):
        return "downgrade_or_missing_fee"  # assessed well under schedule
    return "under_assessment"


def check_assessments(txns, schedule, tol_dollars=Decimal("0.01"),
                      tol_bps=Decimal("1")):
    """Flag every txn whose assessed interchange is off schedule.

    A txn is an exception only when BOTH the dollar variance exceeds
    tol_dollars and the bps variance exceeds tol_bps, so rounding on
    small tickets and trivial bps noise on large ones stay quiet.
    Unknown program/category pairs raise: an unmapped assessment is a
    monitoring gap, never silently passed.
    """
    rates = {(r.program, r.category): r for r in schedule}
    exceptions = []
    for t in txns:
        key = (t.program, t.category)
        if key not in rates:
            raise KeyError(f"no schedule rate for {key} (txn {t.txn_id})")
        expected = rates[key].expected(t.amount)
        variance = _money(t.assessed - expected)
        variance_bps = (variance / t.amount * Decimal(10_000)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
        if abs(variance) > tol_dollars and abs(variance_bps) > tol_bps:
            exceptions.append(Exception_(
                t.txn_id, t.client, t.program, t.category, t.month,
                t.amount, expected, t.assessed, variance, variance_bps,
                classify(variance, t.amount)))
    return exceptions


def driver_monitor(txns, schedule, baseline_month, current_month,
                   drift_bps=Decimal("5")):
    """Per client/program KPIs for the current month vs a baseline month.

    Flags groups whose effective interchange rate (assessed / volume, in
    bps) moved more than drift_bps from baseline — the ongoing-monitoring
    signal that a program, mix, or processing change needs investigation.
    """
    exceptions = {e.txn_id for e in check_assessments(txns, schedule)}
    groups = {}
    for t in txns:
        if t.month not in (baseline_month, current_month):
            continue
        g = groups.setdefault((t.client, t.program), {
            "client": t.client, "program": t.program,
            "baseline_volume": Decimal(0), "baseline_assessed": Decimal(0),
            "volume": Decimal(0), "assessed": Decimal(0),
            "txns": 0, "exceptions": 0})
        if t.month == baseline_month:
            g["baseline_volume"] += t.amount
            g["baseline_assessed"] += t.assessed
        else:
            g["volume"] += t.amount
            g["assessed"] += t.assessed
            g["txns"] += 1
            g["exceptions"] += t.txn_id in exceptions
    rows = []
    for g in groups.values():
        def rate(assessed, volume):
            if volume == 0:
                return None
            return (assessed / volume * Decimal(10_000)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)
        base = rate(g["baseline_assessed"], g["baseline_volume"])
        cur = rate(g["assessed"], g["volume"])
        drift = None if base is None or cur is None else cur - base
        rows.append({**g, "baseline_rate_bps": base, "rate_bps": cur,
                     "drift_bps": drift,
                     "exception_rate": (round(g["exceptions"] / g["txns"], 4)
                                        if g["txns"] else 0.0),
                     "flagged": drift is not None and abs(drift) > drift_bps})
    return sorted(rows, key=lambda r: (r["client"], r["program"]))


def sql_kpis(txns, schedule):
    """Load the batch into SQLite and aggregate KPIs with SQL.

    Returns one row per client/program/month. Money is stored as integer
    cents so SQL sums are exact; totals reconcile against Python below.
    """
    rates = {(r.program, r.category): r for r in schedule}
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE assessed (txn_id TEXT, client TEXT, "
                "program TEXT, month TEXT, amount_cents INTEGER, "
                "assessed_cents INTEGER, expected_cents INTEGER)")
    for t in txns:
        expected = rates[(t.program, t.category)].expected(t.amount)
        con.execute("INSERT INTO assessed VALUES (?,?,?,?,?,?,?)",
                    (t.txn_id, t.client, t.program, t.month,
                     int(_money(t.amount) * 100), int(_money(t.assessed) * 100),
                     int(expected * 100)))
    cur = con.execute(
        "SELECT client, program, month, COUNT(*), SUM(amount_cents), "
        "SUM(assessed_cents), SUM(expected_cents), "
        "SUM(assessed_cents - expected_cents) "
        "FROM assessed GROUP BY client, program, month "
        "ORDER BY client, program, month")
    rows = [{"client": r[0], "program": r[1], "month": r[2], "txns": r[3],
             "volume": Decimal(r[4]) / 100, "assessed": Decimal(r[5]) / 100,
             "expected": Decimal(r[6]) / 100, "variance": Decimal(r[7]) / 100}
            for r in cur.fetchall()]
    con.close()
    # Reconcile: SQL assessed total must equal the Python total to the cent.
    sql_total = sum((r["assessed"] for r in rows), Decimal(0))
    py_total = sum((_money(t.assessed) for t in txns), Decimal(0))
    if sql_total != py_total:
        raise ValueError(f"SQL/Python assessed mismatch: {sql_total} vs {py_total}")
    return rows


def remediation_queue(exceptions):
    """Group exceptions into a claims/rebalance queue by client and cause.

    Ranked by absolute dollar impact; net_variance > 0 means the client
    was over-assessed and is owed a rebalance credit.
    """
    groups = {}
    for e in exceptions:
        g = groups.setdefault((e.client, e.cause), {
            "client": e.client, "cause": e.cause, "items": 0,
            "net_variance": Decimal(0), "gross_impact": Decimal(0)})
        g["items"] += 1
        g["net_variance"] += e.variance
        g["gross_impact"] += abs(e.variance)
    queue = []
    for g in groups.values():
        g["direction"] = ("credit_client" if g["net_variance"] > 0
                          else "debit_client" if g["net_variance"] < 0
                          else "net_zero")
        queue.append(g)
    return sorted(queue, key=lambda g: -g["gross_impact"])


def amount_outliers(txns, z_threshold=3.5):
    """Median/MAD modified z-score outliers on transaction amount, per
    program — an auditable anomaly rule for investigation triage."""
    by_program = {}
    for t in txns:
        by_program.setdefault(t.program, []).append(t)
    flagged = []
    for program, group in by_program.items():
        amounts = [float(t.amount) for t in group]
        med = statistics.median(amounts)
        mad = statistics.median([abs(a - med) for a in amounts])
        if mad == 0:
            continue
        for t in group:
            z = 0.6745 * (float(t.amount) - med) / mad
            if abs(z) > z_threshold:
                flagged.append((t.txn_id, program, round(z, 2)))
    return sorted(flagged)


def compliance_report(txns, schedule, baseline_month, current_month):
    """Plain-text monitoring summary for stakeholders."""
    exceptions = check_assessments(txns, schedule)
    queue = remediation_queue(exceptions)
    drivers = driver_monitor(txns, schedule, baseline_month, current_month)
    lines = [
        f"Interchange compliance monitoring — {current_month} "
        f"(baseline {baseline_month})",
        f"Transactions checked: {len(txns)}; exceptions: {len(exceptions)} "
        f"({len(exceptions) / len(txns):.1%} of batch)" if txns else
        "Transactions checked: 0",
        "Remediation queue (by dollar impact):",
    ]
    for g in queue:
        lines.append(
            f"  {g['client']} / {g['cause']}: {g['items']} items, "
            f"net ${g['net_variance']} ({g['direction']})")
    flagged = [d for d in drivers if d["flagged"]]
    lines.append(f"Driver groups flagged for rate drift: {len(flagged)}")
    for d in flagged:
        lines.append(
            f"  {d['client']} / {d['program']}: {d['baseline_rate_bps']} -> "
            f"{d['rate_bps']} bps (drift {d['drift_bps']} bps), "
            f"exception rate {d['exception_rate']:.1%}")
    return "\n".join(lines) + "\n"
