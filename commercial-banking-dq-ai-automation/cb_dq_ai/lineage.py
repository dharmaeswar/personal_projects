"""Metadata catalog, business definitions and lineage.

The governance documentation layer: every governed field has a
plain-language business definition, an owner and a source system, and
every downstream field traces back to its source table. This is the
documentation a data steward and an auditor both read.
"""

CATALOG = {
    # field -> {definition, owner, source_system, sensitivity}
    "borrowers.risk_rating": {
        "definition": "Internal 1-6 credit risk rating for the borrower; 1 is lowest risk.",
        "owner": "Credit Risk Steward",
        "source_system": "origination",
        "sensitivity": "Internal",
    },
    "loans.loan_id": {
        "definition": "Unique identifier for a commercial loan facility.",
        "owner": "Data Engineering",
        "source_system": "origination",
        "sensitivity": "Internal",
    },
    "loans.outstanding_amt": {
        "definition": "Current outstanding balance on the facility in USD; must be >= 0 "
                      "and never exceed the commitment amount.",
        "owner": "Loan Operations Steward",
        "source_system": "servicing",
        "sensitivity": "Confidential",
    },
    "loans.commitment_amt": {
        "definition": "Total committed amount of the facility in USD.",
        "owner": "Loan Operations Steward",
        "source_system": "origination",
        "sensitivity": "Confidential",
    },
    "loans.maturity_date": {
        "definition": "Contractual maturity date; must be after the origination date.",
        "owner": "Loan Operations Steward",
        "source_system": "origination",
        "sensitivity": "Internal",
    },
    "payments.amount": {
        "definition": "Payment amount applied to a loan in USD; must be positive.",
        "owner": "Loan Operations Steward",
        "source_system": "servicing",
        "sensitivity": "Confidential",
    },
    "payments.loan_id": {
        "definition": "Loan the payment applies to; must exist in the loans table.",
        "owner": "Data Engineering",
        "source_system": "servicing",
        "sensitivity": "Internal",
    },
}

# field -> upstream fields it is derived from (lineage).
LINEAGE = {
    "loans.outstanding_amt": ["servicing.loan_balances", "origination.commitments"],
    "payments.amount": ["servicing.payment_feed"],
    "borrowers.risk_rating": ["origination.credit_assessment"],
    "mart.segment_outstanding": ["loans.outstanding_amt", "borrowers.segment"],
    "dashboard.dq_score": ["controls.DQ-01", "controls.DQ-02", "controls.DQ-03",
                           "controls.DQ-04", "controls.DQ-05", "controls.DQ-06",
                           "controls.DQ-07", "controls.DQ-08", "controls.DQ-09",
                           "controls.DQ-10", "controls.DQ-11"],
}


def definition(field):
    """Plain-language definition for a governed field, or None."""
    entry = CATALOG.get(field)
    return entry["definition"] if entry else None


def lineage(field):
    """Upstream sources for a field, or an empty list."""
    return list(LINEAGE.get(field, []))


def catalog_table():
    """The full catalog as a list of rows for reports."""
    return [
        {"field": field, **meta} for field, meta in sorted(CATALOG.items())
    ]


def coverage(results):
    """Share of catalogued governed fields covered by at least one control."""
    covered = {r.asset for r in results}
    total = len(CATALOG)
    hit = sum(1 for field in CATALOG if field in covered)
    return {"governed_fields": total, "fields_with_controls": hit,
            "coverage": round(hit / total, 2) if total else 0.0}
