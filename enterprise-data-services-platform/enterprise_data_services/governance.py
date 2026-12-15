"""Data governance: classification, PII masking, retention.

Governance is enforced in code, not in a document: columns are classified
(PII / confidential / internal), PII is masked before gold tables are
published, and retention policies expire rows past their retention window
instead of keeping them forever.
"""

import hashlib

import pandas as pd

# Column -> classification. Anything tagged PII is masked before publishing.
CLASSIFICATIONS = {
    "customer_id": "PII",
    "payment_type": "confidential",
    "amount": "confidential",
    "transaction_id": "internal",
    "store_id": "internal",
    "product_id": "internal",
    "category": "internal",
    "channel": "internal",
    "quantity": "internal",
    "event_ts": "internal",
    "ingested_at": "internal",
}

# Table -> retention in days. Bronze is raw and short-lived; gold aggregates
# are kept longer because they no longer carry row-level PII.
RETENTION_POLICIES = {
    "bronze_events": 90,
    "silver_events": 365,
    "gold_daily": 730,
}


def classify_columns(columns):
    """Return {column: classification}; unlisted columns are 'unclassified'."""
    return {c: CLASSIFICATIONS.get(c, "unclassified") for c in columns}


def mask_pii(df, columns):
    """Replace PII values with a stable one-way hash so a masked value still
    joins across tables but can never be reversed to the original."""
    out = df.copy()
    for col in columns:
        if col in out.columns:
            out[col] = out[col].astype(str).map(
                lambda v: "masked:" + hashlib.sha256(v.encode()).hexdigest()[:12]
            )
    return out


def apply_retention(df, date_col, retention_days, as_of):
    """Split a frame into kept rows and expired rows under a retention policy.
    Expired rows are returned, not deleted silently, so the sweep is auditable."""
    frame = df.copy()
    frame[date_col] = pd.to_datetime(frame[date_col])
    cutoff = pd.Timestamp(as_of) - pd.Timedelta(days=retention_days)
    kept = frame[frame[date_col] >= cutoff].reset_index(drop=True)
    expired = frame[frame[date_col] < cutoff].reset_index(drop=True)
    return kept, expired


def retention_report(table, kept, expired, retention_days):
    return (
        f"{table}: retention {retention_days}d, kept {len(kept)} rows, "
        f"expired {len(expired)} rows"
    )
