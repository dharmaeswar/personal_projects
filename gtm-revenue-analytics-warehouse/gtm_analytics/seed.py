"""Deterministic synthetic GTM source data.

Sources mirror the JD's source systems: Salesforce (opportunities),
HubSpot (contacts), Amplitude (product usage events) and billing
(invoices). All data is synthetic and seeded; nothing here is real
Together AI, Salesforce, HubSpot, Amplitude or customer data.
Every record carries its source system and schema version.
"""
from __future__ import annotations

SCHEMA_VERSIONS = {
    "salesforce_opportunity": "v3",
    "hubspot_contact": "v2",
    "amplitude_usage_event": "v1",
    "billing_invoice": "v2",
}

ACCOUNTS = [
    {"account_id": "ACC-1001", "account_name": "Acme Robotics", "segment": "Enterprise",
     "industry": "Manufacturing", "region": "North America", "created_date": "2025-02-10"},
    {"account_id": "ACC-1002", "account_name": "Beacon Health", "segment": "Mid-Market",
     "industry": "Healthcare", "region": "North America", "created_date": "2025-03-04"},
    {"account_id": "ACC-1003", "account_name": "Cobalt Labs", "segment": "Enterprise",
     "industry": "AI Software", "region": "Europe", "created_date": "2025-01-22"},
    {"account_id": "ACC-1004", "account_name": "Delta Freight", "segment": "SMB",
     "industry": "Logistics", "region": "North America", "created_date": "2025-05-19"},
    {"account_id": "ACC-1005", "account_name": "Everline Retail", "segment": "Mid-Market",
     "industry": "Retail", "region": "Europe", "created_date": "2025-04-11"},
]

OPPORTUNITIES = [
    {"opportunity_id": "OPP-2001", "account_id": "ACC-1001", "name": "Acme - Inference Platform",
     "stage": "Closed Won", "amount_usd": 240000.0, "created_date": "2026-08-03",
     "close_date": "2026-10-15", "owner": "a.rep", "source": "Outbound"},
    {"opportunity_id": "OPP-2002", "account_id": "ACC-1001", "name": "Acme - Fine-tuning Add-on",
     "stage": "Negotiation", "amount_usd": 120000.0, "created_date": "2026-09-21",
     "close_date": "2026-12-18", "owner": "a.rep", "source": "Expansion"},
    {"opportunity_id": "OPP-2003", "account_id": "ACC-1002", "name": "Beacon - Clinical Inference",
     "stage": "Proposal", "amount_usd": 85000.0, "created_date": "2026-10-02",
     "close_date": "2026-12-30", "owner": "b.rep", "source": "Inbound"},
    {"opportunity_id": "OPP-2004", "account_id": "ACC-1003", "name": "Cobalt - Pretraining Cluster",
     "stage": "Closed Won", "amount_usd": 480000.0, "created_date": "2026-07-14",
     "close_date": "2026-09-30", "owner": "c.rep", "source": "Partner"},
    {"opportunity_id": "OPP-2005", "account_id": "ACC-1003", "name": "Cobalt - RL Fine-tuning",
     "stage": "Qualification", "amount_usd": 150000.0, "created_date": "2026-10-20",
     "close_date": "2027-01-29", "owner": "c.rep", "source": "Outbound"},
    {"opportunity_id": "OPP-2006", "account_id": "ACC-1004", "name": "Delta - Route Optimization API",
     "stage": "Closed Lost", "amount_usd": 42000.0, "created_date": "2026-08-25",
     "close_date": "2026-10-30", "owner": "d.rep", "source": "Inbound"},
    {"opportunity_id": "OPP-2007", "account_id": "ACC-1005", "name": "Everline - Recommendations",
     "stage": "Proposal", "amount_usd": 96000.0, "created_date": "2026-10-12",
     "close_date": "2027-01-15", "owner": "b.rep", "source": "Outbound"},
    {"opportunity_id": "OPP-2008", "account_id": "ACC-1005", "name": "Everline - Search Embeddings",
     "stage": "Prospecting", "amount_usd": 38000.0, "created_date": "2026-11-10",
     "close_date": "2027-02-27", "owner": "b.rep", "source": "Inbound"},
]

CONTACTS = [
    {"contact_id": "CON-3001", "account_id": "ACC-1001", "email": "ops@acme.example",
     "role": "Head of ML Platform", "lead_source": "Outbound", "created_date": "2025-02-10"},
    {"contact_id": "CON-3002", "account_id": "ACC-1002", "email": "data@beacon.example",
     "role": "Director of Data", "lead_source": "Inbound", "created_date": "2025-03-04"},
    {"contact_id": "CON-3003", "account_id": "ACC-1003", "email": "eng@cobalt.example",
     "role": "CTO", "lead_source": "Partner", "created_date": "2025-01-22"},
    {"contact_id": "CON-3004", "account_id": "ACC-1004", "email": "it@delta.example",
     "role": "IT Manager", "lead_source": "Inbound", "created_date": "2025-05-19"},
    {"contact_id": "CON-3005", "account_id": "ACC-1005", "email": "ecom@everline.example",
     "role": "VP Engineering", "lead_source": "Outbound", "created_date": "2025-04-11"},
]

USAGE_EVENTS = [
    {"event_id": "EVT-4001", "account_id": "ACC-1001", "event_type": "inference_request",
     "event_date": "2026-11-02", "tokens": 1200000, "latency_ms_p50": 210},
    {"event_id": "EVT-4002", "account_id": "ACC-1001", "event_type": "inference_request",
     "event_date": "2026-11-03", "tokens": 1450000, "latency_ms_p50": 198},
    {"event_id": "EVT-4003", "account_id": "ACC-1003", "event_type": "fine_tune_job",
     "event_date": "2026-11-02", "tokens": 860000, "latency_ms_p50": 0},
    {"event_id": "EVT-4004", "account_id": "ACC-1003", "event_type": "inference_request",
     "event_date": "2026-11-03", "tokens": 2310000, "latency_ms_p50": 224},
    {"event_id": "EVT-4005", "account_id": "ACC-1002", "event_type": "inference_request",
     "event_date": "2026-11-03", "tokens": 410000, "latency_ms_p50": 245},
    {"event_id": "EVT-4006", "account_id": "ACC-1005", "event_type": "inference_request",
     "event_date": "2026-11-03", "tokens": 680000, "latency_ms_p50": 231},
]

INVOICES = [
    {"invoice_id": "INV-5001", "account_id": "ACC-1001", "invoice_date": "2026-10-01",
     "amount_usd": 20000.0, "status": "paid", "period": "2026-10"},
    {"invoice_id": "INV-5002", "account_id": "ACC-1001", "invoice_date": "2026-11-01",
     "amount_usd": 20000.0, "status": "paid", "period": "2026-11"},
    {"invoice_id": "INV-5003", "account_id": "ACC-1003", "invoice_date": "2026-10-01",
     "amount_usd": 40000.0, "status": "paid", "period": "2026-10"},
    {"invoice_id": "INV-5004", "account_id": "ACC-1003", "invoice_date": "2026-11-01",
     "amount_usd": 40000.0, "status": "paid", "period": "2026-11"},
    {"invoice_id": "INV-5005", "account_id": "ACC-1002", "invoice_date": "2026-11-01",
     "amount_usd": 7083.33, "status": "paid", "period": "2026-11"},
]


def all_sources():
    """Return every seeded source as (source_name, records) pairs."""
    return [
        ("salesforce_opportunity", OPPORTUNITIES),
        ("hubspot_contact", CONTACTS),
        ("amplitude_usage_event", USAGE_EVENTS),
        ("billing_invoice", INVOICES),
    ]
