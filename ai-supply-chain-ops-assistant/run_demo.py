"""End-to-end demo: knowledge, analytics, workflow draft + approval, eval."""

from ai_ops.analytics import answer as analytics_answer
from ai_ops.edi_reporting import demo_report
from ai_ops.evaluate import run_eval
from ai_ops.integrations import IntegrationGateway, demo_calls
from ai_ops.knowledge import answer as knowledge_answer
from ai_ops.workflows import WorkflowStore, draft_reorders


def main():
    print("== Knowledge discovery ==")
    for q in (
        "How is the reorder point calculated?",
        "What do we do when a delivery carton count does not match the shipping notice?",
        "What discount do employees get on pet insurance?",
    ):
        result = knowledge_answer(q)
        print(f"Q: {q}")
        print(f"A: {result['answer']}")
        print(f"   sources: {[s['id'] for s in result['sources']]} abstained={result['abstained']}")

    print("\n== Analytics ==")
    for q in ("What is the fill rate?", "Which SKUs are in stockout?", "Which rows have low cover?"):
        result = analytics_answer(q)
        print(f"Q: {q}\nA: {result['answer']}\n   method: {result['method']}")

    print("\n== Workflow automation (human review required) ==")
    store = WorkflowStore()
    tasks, created = draft_reorders(store)
    print(f"Drafted {len(tasks)} reorder tasks ({created} new).")
    for task in tasks:
        print(f"  {task['id']} [{task['status']}] {task['sku']} at {task['warehouse']}: {task['detail']}")
    if tasks:
        approved = store.review(tasks[0]["id"], approve=True, reviewer="operator-demo")
        print(f"Human approved {approved['id']}; the rest stay drafts until reviewed.")
        print(f"Audit log: {store.audit}")

    print("\n== EDI 852/867 supplier reporting ==")
    edi = demo_report()
    print(f"Parsed {len(edi['records_852'])} 852 activity records and "
          f"{len(edi['records_867'])} 867 transfer records.")
    print(f"Validation issues: {len(edi['issues'])}.")
    for row in edi["reconciliation"]:
        print(f"  {row['product']} at {row['dc']}: reported {row.get('qty_on_hand')} "
              f"vs internal {row.get('internal_on_hand')} "
              f"(variance {row['variance']}, flagged={row['flagged']})")
    for card in edi["scorecard"]:
        print(f"  {card['supplier']}: sold {card['units_sold']}, resold "
              f"{card['units_resold']}, on hand {card['reported_on_hand']}, "
              f"{card['weeks_of_supply']} weeks of supply, "
              f"{card['reconciliation_flags']} reconciliation flags")

    print("\n== AI evaluation (representative tasks) ==")
    report = run_eval()
    print(f"Passed {report['passed']}/{report['total']} (pass rate {report['pass_rate']}).")
    for r in report["results"]:
        print(f"  {'PASS' if r['passed'] else 'FAIL'} {r['id']}: {r['note']}")

    print("\n== Enterprise integrations (access control + human review + cost/latency) ==")
    gateway = IntegrationGateway()
    summary = demo_calls(gateway, WorkflowStore())
    for call in gateway.calls:
        status = "OK" if call["ok"] else f"REFUSED ({call['error']})"
        print(f"  {call['role']} -> {call['system']}.{call['operation']}: {status}")
    print(f"Usage: {summary['successful_calls']} ok / {summary['refused_calls']} refused, "
          f"total cost {summary['total_cost_units']} units, "
          f"p50 latency {summary['p50_latency_ms']} ms, p95 {summary['p95_latency_ms']} ms.")


if __name__ == "__main__":
    main()
