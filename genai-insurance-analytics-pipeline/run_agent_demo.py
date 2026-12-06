"""Demo: agentic claims-servicing run over the seeded warehouse.

Runs the seeded pipeline data through the agent: one low-value claim
question (completes), one high-value claim question (pauses for human
approval, then is approved), one claim-filed event, and the seeded
evaluation harness. No network, no LLM, no credentials.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genai_pipeline import agentic, analytics, ingest, seed  # noqa: E402


def main():
    workdir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           ".demo-work")
    os.makedirs(os.path.join(workdir, "data"), exist_ok=True)
    seed.generate(os.path.join(workdir, "data"))
    db = os.path.join(workdir, "warehouse.db")
    ingest.ingest(os.path.join(workdir, "data"), db)
    mart = analytics.build_marts(db)["claims_mart"]
    claims = {row["claim_id"]: dict(row) for row in mart}
    policies = {f"P{i:04d}": {"policy_id": f"P{i:04d}",
                              "employer": f"Employer {i}", "product": "STD",
                              "premium_monthly": 100.0 + i,
                              "lives_covered": 10 + i}
                for i in range(1, 61)}
    premiums = [{"policy_id": f"P{i:04d}", "amount": 100.0 + i}
                for i in range(1, 61) for _ in range(3)]

    run = agentic.run_agent("What is the status of claim C0001?",
                            claims, policies, premiums)
    print("Q: What is the status of claim C0001?")
    print(f"Status: {run['status']} | grounded: {run['grounded']} | "
          f"citations: {run['citations']}")
    print(f"A: {run['answer']}\n")

    big = dict(claims["C0001"])
    big["amount"] = 25000.00
    claims["C0001"] = big
    run2 = agentic.run_agent(
        "What is the status of claim C0001?", claims, policies, premiums)
    print("Q: What is the status of claim C0001? (amount raised to $25000.00)")
    print(f"Status: {run2['status']} (human-in-the-loop gate)")
    resolved = agentic.resolve_approval(run2, approved=True)
    print(f"After human approval: {resolved['status']}\n")

    queue = agentic.EventQueue()
    queue.emit("claim_filed", {"claim_id": "C0002"})
    queue.drain(lambda event: agentic.handle_claim_filed(
        event, claims, policies, premiums))
    print(f"Event claim_filed C0002 -> run status: "
          f"{queue.handled[0]['status']}\n")

    report = agentic.evaluate_agent(claims, policies, premiums)
    print("Evaluation harness (3 seeded cases):")
    for key, value in report.items():
        print(f"  {key}: {value}")
    print("\nDemo complete.")


if __name__ == "__main__":
    main()
