# Tableau KPI Dashboard Delivery

A portfolio project for the Cigna **Business Analytics Advisor** role
(Workday req 26014848, New York NY): the dashboard-delivery work the
posting describes — complex SQL KPIs, Tableau workbook specs, a Tableau
Server publish step with permission groups and extract refresh, and
self-service reports for business users.

**All data is synthetic and seeded (seed 42).** No real Cigna, member,
claim or product data is used, and nothing here drives real Tableau or
Tableau Server: the workbook is a JSON spec in Tableau's shape and the
Server publish is a local simulation of its permission and refresh
rules, so the whole delivery pipeline can be tested end to end.

## The problem

Product teams need KPI dashboards they can trust — "what is cost per
member per month by product line, which channel denies most, and are
we above target?" — but hand-built dashboards drift: each one re-writes
its KPI SQL, its measures disagree between sheets, and the publish
step (who can see it, when the extract refreshes) is a manual
afterthought. A stale extract or a wrong permission ships silently.

This project automates the delivery so every dashboard goes through
the same governed path: validated claims -> complex SQL KPIs ->
workbook spec validated against the data source -> Server publish
with permission groups and a refresh schedule -> self-service exports.

## What it does

- **Seed** (`tableau_delivery/seed.py`) — 240 synthetic members across
  4 product lines (Medical, Pharmacy, Dental, Behavioral Health) and
  3 channels, 1,814 claims over May–Oct 2026, plus PMPM targets per
  product line. The fixture plants 3 bad claims (negative paid amount,
  unknown member, duplicate claim id).
- **KPI SQL** (`tableau_delivery/kpi.py`) — complex SQL with CTEs and
  `LAG()` window functions: claims, total paid, PMPM, denial rate and
  month-over-month PMPM change by product line; the same by channel;
  a monthly PMPM trend; and variance vs target for the latest month.
  Bad rows are quarantined first and never enter a KPI. Python totals
  are reconciled against SQL totals; the run fails on any mismatch
  over 0.01.
- **Workbook spec** (`tableau_delivery/workbook.py`) — a Tableau-style
  workbook JSON: data source, 4 calculated fields (PMPM, Denial Rate,
  MoM PMPM Change, Variance vs Target), 5 sheets (KPI tile, bars,
  line, detail table) and 2 dashboards. `validate_workbook` rejects
  unknown measures, dimensions or filters, sheets with no measures,
  and dashboards naming missing sheets.
- **Server publish** (`tableau_delivery/server.py`) — a simulation of
  the Tableau Server publish step: 3 permission groups (Product
  Leadership Viewer, Analytics Team Editor, BI Admins Admin), an
  Admin group required, conflicting roles for one group rejected,
  and a daily 06:00 extract refresh with staleness detection.
- **Self-service** (`tableau_delivery/self_service.py`) — Excel-ready
  KPI CSVs, a plain HTML dashboard, and a stakeholder summary in
  plain language with findings and recommendations.
- **Member trigger report** (`tableau_delivery/triggers.py`, added Dec 8,
  2026 for the Gallagher Senior Stella Data Analyst role) — scores every
  member on paid cost, claim frequency, denials and recent activity and
  tiers them High / Medium / Low into a ranked trigger list for clinical
  intervention, outreach and navigation support, with a modelled
  cost-avoidance estimate (10% of High-priority members' paid cost,
  labelled as an assumption, not a measured outcome). Quarantined claims
  never enter a score. Exported as `trigger_report.csv`.

## How to run

```bash
python -m pytest tests/ -q
python run.py
```

## Demo results (as of 2026-12-08)

- 240 members, 1,814 claims (May–Oct 2026); 3 bad claims quarantined
  (negative paid amount, unknown member, duplicate claim id) and
  excluded from every KPI; Python/SQL reconciliation passes.
- Workbook "Health Plan Product KPIs": 5 sheets, 2 dashboards,
  4 calculated fields, 0 validation errors.
- Published (simulated) to site "Cigna Analytics", project "Product
  Performance": workbook `cdac5c3d8d05`, 3 permission groups, daily
  extract refresh at 06:00.
- Top product line: Medical, $112,045.33 paid, average PMPM $435.88,
  denial rate 9.42%. Highest cost vs target: Dental, 7.49% above its
  $175.00 target PMPM. PMPM trend: $229.20 (May) to $217.95 (Oct),
  -14.69% month over month.
- Self-service exports: 4 KPI CSVs, an HTML dashboard and a
  stakeholder summary in `dashboards/`.

## Tests

24 tests pass (`python -m pytest tests/ -q`): seed determinism and
counts, quarantine of all 3 planted bad rows, reconciliation, KPI
math and trend windows, workbook validation (valid spec, unknown
measure/dimension/filter, missing sheet), publish rules (permissions,
Admin required, conflicting roles, refresh interval), permission
checks (Viewer cannot edit, Editor cannot admin), staleness, and
self-service exports.

## Honest limits

- Local, single-process, standard-library-only Python plus pytest.
  The SQLite claims mart stands in for the enterprise warehouse; the
  workbook JSON mirrors Tableau's structure but is not a `.twbx` and
  has not been opened in Tableau Desktop.
- The Server publish is a simulation of Tableau Server's permission
  and refresh concepts, not a call to any Tableau API: no real
  workbook was published, no real permission group was changed, and
  no real extract was refreshed. The permission rules it enforces
  (role hierarchy, one role per group, Admin required) match the
  concepts; the enforcement itself is local code.
- The data is synthetic and seeded; PMPM targets are invented
  round numbers, not Cigna targets, and no finding here describes
  any real product line, channel or member.
