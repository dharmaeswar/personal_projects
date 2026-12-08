"""Demo: AI-ready payment data platform for American Express Req 26013159.

A seeded stream of 200 synthetic payment authorization events flows
through validation and quarantine into per-card 24h feature marts, a
local vector index answers retrieval questions over payment-product
docs, a small evaluation harness scores that retrieval, and a
Responsible AI governance scan flags a planted unmasked card number.
All data is synthetic; no real Amex system or cardholder data is used.
"""
from __future__ import annotations

from data_platform.ai_payments import run_demo

if __name__ == "__main__":
    result = run_demo()
    print(f"events: {result['events_seeded']} seeded, "
          f"{result['events_valid']} valid, "
          f"{result['events_quarantined']} quarantined")
    for row in result["quarantine"]:
        print(f"  quarantined {row['auth_id']}: {'; '.join(row['errors'])}")
    print(f"feature marts: {result['marts']}")
    print(f"retrieval recall@3: {result['retrieval_eval']['recall_at_k']}, "
          f"MRR: {result['retrieval_eval']['mrr']}")
    print(f"PAN findings: {len(result['pan_findings'])}")
    for finding in result["pan_findings"]:
        print(f"  {finding['finding']}: {finding['masked']}")
