"""Synthetic Commercial Banking data for the DQ + AI automation demo.

All borrowers, loans and payments are invented and seeded in code. No real
bank, borrower or account data is used. A small set of defects is planted on
purpose so the quality controls have real failures to catch.
"""

import sqlite3

BORROWERS = [
    # borrower_id, name, segment, industry, risk_rating (1-6), region, source
    ("B1001", "BlueRock Packaging Co", "Middle Market", "Manufacturing", 3, "West", "origination"),
    ("B1002", "Cascade Foods LLC", "Middle Market", "Food Processing", 2, "Midwest", "origination"),
    ("B1003", "Harbor Freight Lines", "Small Business", "Transportation", 4, "South", "servicing"),
    ("B1004", "Summit Health Group", "Middle Market", "Healthcare", 2, "West", "origination"),
    ("B1005", "Prairie Grain Co-op", "Small Business", "Agriculture", 5, "Midwest", "servicing"),
    ("B1006", "Northgate Retail Inc", "Middle Market", "Retail", 3, "Northeast", "origination"),
    ("B1007", "Atlas Machine Works", "Middle Market", "Manufacturing", 4, "Midwest", "servicing"),
    ("B1008", "Beacon Software LLC", "Small Business", "Technology", 1, "West", "origination"),
    # Planted defect: missing risk rating (completeness failure).
    ("B1009", "Delta Logistics LLC", "Small Business", "Transportation", None, "South", "servicing"),
    ("B1010", "Ironwood Capital LLC", "Middle Market", "Real Estate", 3, "Northeast", "origination"),
]

LOANS = [
    # loan_id, borrower_id, facility_type, commitment, outstanding, orig, maturity, status, source
    ("L2001", "B1001", "Term Loan", 5_000_000, 4_200_000, "2023-03-15", "2028-03-15", "Active", "origination"),
    ("L2002", "B1001", "Revolver", 2_000_000, 750_000, "2023-03-15", "2026-03-15", "Active", "origination"),
    ("L2003", "B1002", "Term Loan", 8_000_000, 7_100_000, "2022-06-01", "2027-06-01", "Active", "origination"),
    ("L2004", "B1003", "Term Loan", 1_200_000, 980_000, "2024-01-10", "2029-01-10", "Active", "servicing"),
    ("L2005", "B1004", "CRE", 12_000_000, 11_400_000, "2021-11-20", "2031-11-20", "Active", "origination"),
    ("L2006", "B1005", "Term Loan", 900_000, 640_000, "2024-05-01", "2029-05-01", "Active", "servicing"),
    ("L2007", "B1006", "Revolver", 3_500_000, 1_100_000, "2023-09-01", "2026-09-01", "Active", "origination"),
    ("L2008", "B1007", "Term Loan", 6_500_000, 5_900_000, "2022-02-14", "2027-02-14", "Active", "servicing"),
    ("L2009", "B1008", "Term Loan", 750_000, 520_000, "2024-08-19", "2029-08-19", "Active", "origination"),
    ("L2010", "B1010", "CRE", 9_000_000, 8_300_000, "2023-12-05", "2033-12-05", "Active", "origination"),
    # Planted defects below.
    ("L2011", "B1002", "Term Loan", 4_000_000, -50_000, "2023-04-01", "2028-04-01", "Active", "servicing"),  # negative outstanding
    ("L2012", "B1003", "Term Loan", 1_500_000, 1_650_000, "2024-02-01", "2029-02-01", "Active", "servicing"),  # outstanding > commitment
    ("L2013", "B1009", "Term Loan", 2_200_000, 1_900_000, "2025-01-15", "2024-01-15", "Active", "servicing"),  # maturity before origination
    ("L2014", "B9999", "Term Loan", 3_000_000, 2_400_000, "2023-07-01", "2028-07-01", "Active", "servicing"),  # unknown borrower
    ("L2001", "B1001", "Term Loan", 5_000_000, 4_200_000, "2023-03-15", "2028-03-15", "Active", "origination"),  # duplicate loan_id
]

PAYMENTS = [
    # payment_id, loan_id, payment_date, amount, applied_flag, source
    ("P3001", "L2001", "2026-11-01", 85_000, 1, "servicing"),
    ("P3002", "L2001", "2026-12-01", 85_000, 1, "servicing"),
    ("P3003", "L2003", "2026-11-15", 120_000, 1, "servicing"),
    ("P3004", "L2005", "2026-11-20", 210_000, 1, "servicing"),
    ("P3005", "L2008", "2026-11-05", 95_000, 1, "servicing"),
    ("P3006", "L2010", "2026-11-25", 150_000, 1, "servicing"),
    ("P3007", "L2004", "2026-12-02", 40_000, 1, "servicing"),
    # Planted defects: orphan payment and a non-positive amount.
    ("P3008", "L2999", "2026-11-30", 25_000, 1, "servicing"),  # loan does not exist
    ("P3009", "L2006", "2026-12-03", 0, 1, "servicing"),  # zero amount
]

SCHEMA = """
CREATE TABLE borrowers (
    borrower_id TEXT, name TEXT, segment TEXT, industry TEXT,
    risk_rating INTEGER, region TEXT, source_system TEXT);
CREATE TABLE loans (
    loan_id TEXT, borrower_id TEXT, facility_type TEXT,
    commitment_amt REAL, outstanding_amt REAL,
    origination_date TEXT, maturity_date TEXT, status TEXT, source_system TEXT);
CREATE TABLE payments (
    payment_id TEXT, loan_id TEXT, payment_date TEXT,
    amount REAL, applied_flag INTEGER, source_system TEXT);
"""


def build_db(path=":memory:"):
    """Build the seeded SQLite database and return the connection."""
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO borrowers VALUES (?,?,?,?,?,?,?)", BORROWERS)
    conn.executemany("INSERT INTO loans VALUES (?,?,?,?,?,?,?,?,?)", LOANS)
    conn.executemany("INSERT INTO payments VALUES (?,?,?,?,?,?)", PAYMENTS)
    conn.commit()
    return conn


def row_counts(conn):
    return {
        "borrowers": conn.execute("SELECT COUNT(*) FROM borrowers").fetchone()[0],
        "loans": conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0],
        "payments": conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
    }
