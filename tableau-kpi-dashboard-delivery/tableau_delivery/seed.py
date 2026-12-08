"""Synthetic health-plan product data, seeded and deterministic.

Members enroll in one of four product lines through one of three
channels; claims carry a paid amount, a status and a service month.
The fixture plants 3 bad claims on purpose (one negative paid amount,
one claim for an unknown member, one duplicate claim id) so the
validation step has something to quarantine.
"""

import random
import sqlite3

SEED = 42
MONTHS = ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]
PRODUCT_LINES = ["Medical", "Pharmacy", "Dental", "Behavioral Health"]
CHANNELS = ["Employer", "Individual", "Medicare Advantage"]

# Target cost per member per month, by product line (used for variance).
PMPM_TARGET = {"Medical": 420.0, "Pharmacy": 120.0, "Dental": 175.0,
               "Behavioral Health": 210.0}
# Mean paid amount per claim, by product line.
CLAIM_MEAN = {"Medical": 310.0, "Pharmacy": 85.0, "Dental": 120.0,
              "Behavioral Health": 145.0}


def generate(seed=SEED):
    """Return (members, claims, targets) as lists of dicts."""
    rng = random.Random(seed)
    members = []
    for i in range(240):
        line = PRODUCT_LINES[i % len(PRODUCT_LINES)]
        channel = CHANNELS[(i // len(PRODUCT_LINES)) % len(CHANNELS)]
        members.append({
            "member_id": f"M-{i + 1:04d}",
            "product_line": line,
            "channel": channel,
            "enroll_month": MONTHS[i % 2],
            "state": rng.choice(["NY", "CT", "PA", "NJ"]),
        })
    claims = []
    cid = 1
    for m in members:
        n_claims = rng.randint(4, 11)
        for _ in range(n_claims):
            month = rng.choice(MONTHS)
            status = rng.choices(
                ["paid", "denied", "pending"],
                weights=[0.86, 0.09, 0.05])[0]
            mean = CLAIM_MEAN[m["product_line"]]
            paid = round(rng.gauss(mean, mean * 0.45), 2) if status == "paid" else 0.0
            paid = max(paid, 0.0)
            claims.append({
                "claim_id": f"C-{cid:05d}",
                "member_id": m["member_id"],
                "month": month,
                "claim_type": m["product_line"],
                "paid_amount": paid,
                "status": status,
                "service_days": rng.randint(1, 5),
            })
            cid += 1
    # Planted bad rows: negative paid, unknown member, duplicate claim id.
    claims.append({"claim_id": "C-99901", "member_id": "M-0001",
                   "month": "2026-08", "claim_type": "Medical",
                   "paid_amount": -250.00, "status": "paid", "service_days": 2})
    claims.append({"claim_id": "C-99902", "member_id": "M-9999",
                   "month": "2026-08", "claim_type": "Pharmacy",
                   "paid_amount": 75.00, "status": "paid", "service_days": 1})
    claims.append({"claim_id": claims[0]["claim_id"], "member_id": "M-0002",
                   "month": "2026-09", "claim_type": "Dental",
                   "paid_amount": 90.00, "status": "paid", "service_days": 1})
    targets = [{"product_line": line, "month": mo, "target_pmpm": PMPM_TARGET[line]}
               for line in PRODUCT_LINES for mo in MONTHS]
    return members, claims, targets


def open_db(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS members (
            member_id TEXT PRIMARY KEY, product_line TEXT NOT NULL,
            channel TEXT NOT NULL, enroll_month TEXT NOT NULL, state TEXT);
        CREATE TABLE IF NOT EXISTS claims (
            claim_id TEXT NOT NULL, member_id TEXT NOT NULL,
            month TEXT NOT NULL, claim_type TEXT NOT NULL,
            paid_amount REAL NOT NULL, status TEXT NOT NULL,
            service_days INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS pmpm_targets (
            product_line TEXT NOT NULL, month TEXT NOT NULL,
            target_pmpm REAL NOT NULL,
            PRIMARY KEY (product_line, month));
        CREATE TABLE IF NOT EXISTS exceptions (
            claim_id TEXT, reason TEXT NOT NULL, detail TEXT);
    """)
    return conn


def load(conn, dataset):
    members, claims, targets = dataset
    conn.executemany(
        "INSERT INTO members VALUES (:member_id, :product_line, :channel,"
        " :enroll_month, :state)", members)
    conn.executemany(
        "INSERT INTO claims VALUES (:claim_id, :member_id, :month,"
        " :claim_type, :paid_amount, :status, :service_days)", claims)
    conn.executemany(
        "INSERT INTO pmpm_targets VALUES (:product_line, :month, :target_pmpm)",
        targets)
    conn.commit()
