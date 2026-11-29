"""End-to-end demo: ingest batch feeds + a streaming event feed, cleanse,
model, run quality gates, and publish the governed marts.
Run: python3 run_demo.py
"""

import numpy as np
import pandas as pd

from ingestion.batch import PRODUCTS, dedupe_latest, seed_claims, seed_policies
from ingestion.streaming import EventQueue, run_consumer
from orchestration.catalog import Catalog, CatalogEntry
from orchestration.job import build_manifest, run_step
from quality.checks import run_all_gates
from transforms.cleanse import cleanse_claims, cleanse_policies, join_policy_claims


def main():
    state = {}

    def step_ingest_batch():
        policies = dedupe_latest(seed_policies(), "policy_id")
        claims = dedupe_latest(seed_claims(), "claim_id")
        state["policies_raw"], state["claims_raw"] = policies, claims
        return len(policies), len(claims)

    def step_ingest_stream():
        queue = EventQueue()
        rng = np.random.default_rng(7)
        for i in range(60):
            queue.produce(
                rng.choice(["NEW_BUSINESS", "ENDORSEMENT", "LAPSE", "REINSTATE"]),
                f"POL-{10000 + int(rng.integers(0, 120))}",
                {"effective_date": "2026-11-29"},
            )
        queue.produce("BAD_TYPE", "POL-10001", {})  # poison message -> DLQ
        applied, committed = run_consumer(queue)
        state["stream_applied"], state["stream_dlq"] = applied, queue.dlq
        state["stream_committed"] = committed
        return len(applied), len(queue.dlq)

    def step_transform():
        policies, pq = cleanse_policies(state["policies_raw"], PRODUCTS)
        claims, cq = cleanse_claims(state["claims_raw"], set(policies["policy_id"]))
        state["policies"], state["claims"] = policies, claims
        state["quarantine"] = pd.concat([pq, cq], ignore_index=True)
        state["joined"] = join_policy_claims(policies, claims)
        return len(policies), len(claims), len(state["quarantine"])

    def step_model():
        joined = state["joined"]
        mart_policy = joined.assign(
            claim_band=np.where(
                joined["total_claim_amount"] == 0,
                "NO_CLAIMS",
                np.where(
                    joined["total_claim_amount"] <= joined["face_amount"] * 0.10,
                    "LOW_CLAIMS",
                    "HIGH_CLAIMS",
                ),
            )
        )[
            [
                "policy_id",
                "product_code",
                "status",
                "annual_premium",
                "face_amount",
                "claim_count",
                "total_claim_amount",
                "latest_claim_date",
                "claim_band",
            ]
        ]
        mart_product = (
            state["claims"]
            .merge(
                state["policies"][["policy_id", "product_code"]],
                on="policy_id",
                how="left",
            )
            .groupby("product_code")
            .agg(
                claim_count=("claim_id", "count"),
                total_claim_amount=("claim_amount", "sum"),
                avg_claim_amount=("claim_amount", "mean"),
                policies_with_claims=("policy_id", "nunique"),
            )
            .reset_index()
        )
        state["marts"] = {
            "mart_policy_summary": mart_policy,
            "mart_claims_by_product": mart_product,
        }
        return len(mart_policy), len(mart_product)

    steps = {}
    for name, fn in [
        ("ingest_batch", step_ingest_batch),
        ("ingest_stream", step_ingest_stream),
        ("transform", step_transform),
        ("model", step_model),
    ]:
        ok, attempts, result = run_step(name, fn)
        steps[name] = (ok, attempts, result)
        if not ok:
            print(f"STEP FAILED: {name} after {attempts} attempts: {result}")
            return

    gates = run_all_gates(
        state["policies"], state["claims"], state["marts"]
    )
    gates_ok = all(passed for _, passed, _ in gates)

    catalog = Catalog()
    for name, mart in state["marts"].items():
        catalog.register(
            CatalogEntry(
                name=name,
                owner="data-engineering",
                pii="HIGH" if name == "mart_policy_summary" else "LOW",
                lineage=f"bronze -> stg -> int_policy_claims -> {name}",
                row_count=len(mart),
            )
        )

    print("=== Insurance Data Ingestion Pipeline ===")
    print(f"Raw policies: {len(state['policies_raw'])}, raw claims: {len(state['claims_raw'])}")
    print(f"Stream events applied: {len(state['stream_applied'])}, DLQ: {len(state['stream_dlq'])}")
    print(f"Cleansed policies: {len(state['policies'])}, claims: {len(state['claims'])}")
    print(f"Quarantined rows: {len(state['quarantine'])}")
    print(f"Mart rows: " + ", ".join(f"{k}={len(v)}" for k, v in state["marts"].items()))
    print("--- Quality gates ---")
    for name, passed, bad in gates:
        print(f"  {'PASS' if passed else 'FAIL'}  {name} (bad rows: {bad})")
    print(f"Gates overall: {'PASS — marts published' if gates_ok else 'FAIL — marts NOT published'}")
    print("--- Catalog ---")
    for name, entry in catalog.to_dict().items():
        print(f"  {name}: owner={entry['owner']}, pii={entry['pii']}, rows={entry['row_count']}")
        print(f"    lineage: {entry['lineage']}")
    print("--- Run manifest ---")
    print(build_manifest("demo-2026-11-29", steps))


if __name__ == "__main__":
    main()
