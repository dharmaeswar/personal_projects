"""End-to-end demo: two legacy client feeds + a reference API, run through
the pod pipeline into a governed SQLite warehouse, with lineage, a
retrieval index, and a feature-store snapshot.

All data is synthetic and seeded. Nothing here is real client, tax, or
financial data.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from afe_data.agent_governance import (
    AgentAccessControl,
    DeletionLog,
    EvidencePack,
    Identity,
    ci_policy_check,
)
from afe_data.contracts import DataContract
from afe_data.pipeline import PodPipeline
from afe_data.sources import (
    OracleExtractAdapter,
    PostgresDumpAdapter,
    RestApiAdapter,
    SourceProfile,
)

BASE = Path(__file__).parent
DB = BASE / "afe_demo.db"

POSTGRES_V2 = """position_id,client_id,instrument,notional,currency,valuation_date,tax_id
P-1001,ACME,IRS-SWAP-5Y,2500000,USD,2026-11-20,***-11-1001
P-1002,ACME,CDS-IG-3Y,1200000,USD,2026-11-20,***-11-1002
P-1003,GLOBEX,FX-FWD-EURUSD,-750000,EUR,2026-11-20,***-11-1003
P-1004,ACME,IRS-SWAP-10Y,,USD,2026-11-20,***-11-1004
P-1002,ACME,CDS-IG-3Y,1200000,USD,2026-11-20,***-11-1002
"""

ORACLE_EXTRACT = """RISK_ID|CLIENT|INSTRUMENT|NOTIONAL|CCY|VAL_DT
R-2001|ACME|IRS-SWAP-5Y|2500000|USD|2026-11-20
R-2002|GLOBEX|FX-FWD-EURUSD|-750000|EUR|2026-11-20
R-2003|INITECH|BOND-UST-10Y|5000000|USD|2026-11-20
"""

API_PAGES = [
    [{"client_id": "ACME", "legal_name": "Acme Holdings LLC", "jurisdiction": "US-DE"},
     {"client_id": "GLOBEX", "legal_name": "Globex Corp", "jurisdiction": "US-NY"}],
    [{"client_id": "INITECH", "legal_name": "Initech Inc", "jurisdiction": "US-TX"}],
]


def main() -> dict:
    if DB.exists():
        DB.unlink()
    pipe = PodPipeline(DB)

    pg_contract = DataContract(
        dataset="client-positions",
        expected_columns=["position_id", "client_id", "instrument", "notional",
                          "currency", "valuation_date", "tax_id"],
        required_columns=["position_id", "client_id", "instrument", "notional"],
        freshness_hours=24,
        completeness_floor=0.6,
    )
    pg = PostgresDumpAdapter(
        SourceProfile("client-postgres", "Postgres", "on-prem", "client tax ops"),
        POSTGRES_V2, "v2",
    )
    reference_ids = {"ACME", "GLOBEX", "INITECH"}
    result_pg = pipe.run(pg, pg_contract, reference_ids,
                         previous_schema=["position_id", "client_id", "instrument",
                                          "notional", "currency", "valuation_date"])
    # The recorded schema is already v2; the only drift is the newly added
    # tax_id column (additive evolution, non-blocking). The v1 -> v2 rename
    # (pos_id -> position_id) is handled by the transform field map.

    oracle_contract = DataContract(
        dataset="risk-positions",
        expected_columns=["RISK_ID", "CLIENT", "INSTRUMENT", "NOTIONAL", "CCY", "VAL_DT"],
        required_columns=["RISK_ID", "CLIENT", "INSTRUMENT", "NOTIONAL"],
        freshness_hours=24,
        completeness_floor=0.8,
    )
    oracle = OracleExtractAdapter(
        SourceProfile("risk-oracle", "Oracle", "on-prem", "client risk"),
        ORACLE_EXTRACT, "v1",
    )
    result_oracle = pipe.run(oracle, oracle_contract, reference_ids,
                             previous_schema=["RISK_ID", "CLIENT", "INSTRUMENT",
                                              "NOTIONAL", "CCY", "VAL_DT"])

    api = RestApiAdapter(
        SourceProfile("client-reference-api", "REST API", "cloud", "client master data"),
        API_PAGES, fail_page=1,
    )
    api_rows = api.read()

    with sqlite3.connect(DB) as conn:
        positions = conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
        quarantined = conn.execute("SELECT record_id, reason FROM quarantine").fetchall()

    hits = pipe.index.search("IRS swap position ACME", top_k=2)
    features = pipe.feature_store_snapshot()

    # Agent governance: the retrieval agent acts as itself, under a grant.
    access = AgentAccessControl()
    access.provision(Identity("agent-retrieval-1", "agent",
                              groups=("agents-read",), auth="oauth"))
    access.provision(Identity("dana", "human",
                              groups=("data-engineering",), auth="sso"))
    agent_internal = access.can_access("agent-retrieval-1", "client-positions",
                                       "internal", "retrieval")
    agent_restricted = access.can_access("agent-retrieval-1", "client-positions",
                                         "restricted", "retrieval")
    # Deletion evidence: the quarantined P-1004 row is removed everywhere.
    deletions = DeletionLog()
    receipt = deletions.request_deletion("DEL-2026-1202-1", "P-1004", {
        "warehouse": set(), "feature-store": set(), "retrieval-index": set()})
    with sqlite3.connect(DB) as conn:
        published_ids = [r[0] for r in conn.execute(
            "SELECT position_id FROM positions").fetchall()]
    evidence = EvidencePack(
        {"position_id": "internal", "client_id": "internal", "instrument": "internal",
         "notional": "internal", "currency": "internal", "valuation_date": "internal",
         "tax_id": "restricted"},
        access.log,
        [e.record_id for e in pipe.lineage.entries],
        published_ids,
        [receipt])
    evidence_checks = {c.name: c.passed for c in evidence.verify()}
    ci_violations = ci_policy_check(
        {"tax_id": "restricted"}, {"tax_id"},
        [Identity("agent-retrieval-1", "agent")], access.grants,
        ["client-positions"])
    summary = {
        "postgres": result_pg,
        "oracle": result_oracle,
        "api_rows": len(api_rows),
        "api_retries": api.retries_used,
        "positions_loaded": positions,
        "quarantined": [list(q) for q in quarantined],
        "retrieval_top_hit": hits[0].doc_id if hits else None,
        "retrieval_top_score": round(hits[0].score, 3) if hits else None,
        "feature_rows": len(features),
        "lineage_entries": len(pipe.lineage.entries),
        "agent_governance": {
            "agent_internal_allowed": agent_internal,
            "agent_restricted_denied": not agent_restricted,
            "deletion_receipt_complete": receipt.complete,
            "evidence_checks": evidence_checks,
            "evidence_all_passed": evidence.all_passed(),
            "ci_violations": ci_violations,
        },
    }
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    main()
