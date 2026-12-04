"""Demo: the payments agent pack on the enterprise AI agent platform.

Registers a merchant-support agent, flags anomalous transactions with
the pattern-recognition rules, and answers a merchant's chargeback
question grounded in the payments policy RAG index.
"""
from agent_platform import (
    AgentRegistry,
    ToolRegistry,
)
from agent_platform.payments import answer_merchant_question, flag_anomalies

SCOPES = ["payments:read"]


def main() -> None:
    tools = ToolRegistry()
    tools.register_payments_tools()

    registry = AgentRegistry()
    agent = registry.create(
        "merchant-support", "Merchant Support", "platform-team",
        "worldpay-demo",
        "Answer merchant questions only from retrieved payments policy "
        "and transaction records; never invent a figure.",
        ["search_payments_policy", "lookup_transaction", "flag_anomalies",
         "settlement_status"])
    registry.mark_tested(agent.agent_id)
    registry.deploy(agent.agent_id)
    print(f"Agent {agent.agent_id} deployed (version "
          f"{agent.current_version.version}).")

    flagged = flag_anomalies()
    print(f"\nAnomaly scan: {len(flagged)} flagged transaction(s)")
    for item in flagged:
        print(f"  {item['txn_id']}: " + "; ".join(item["reasons"]))

    result = answer_merchant_question(
        "How long does a customer have to dispute a chargeback, "
        "and when does TXN-1001 settle?")
    print(f"\nMerchant question:\n{result['answer']}")
    print(f"Citations: {', '.join(result['citations'])}")

    print(f"\nAudit log: {len(tools.audit_log)} tool call(s) recorded.")


if __name__ == "__main__":
    main()
