"""Demo: run the streaming DAG, then ask the streaming agent a question.

    python run_streaming_demo.py
    python run_streaming_demo.py "When is a title flagged for renewal?"
"""

import sys

from agent_engine.streaming import demo_streaming_agent


def main() -> None:
    question = sys.argv[1] if len(sys.argv) > 1 else (
        "When does a playback session end?")
    result = demo_streaming_agent(question)
    print(f"DAG success: {result['dag_success']} "
          f"({result['dag_duration_ms']} ms)")
    for task in result["dag_tasks"]:
        for name, status in task.items():
            print(f"  - {name}: {status}")
    print(f"Eval: {result['eval']}")
    answer = result["answer"]
    print(f"\nQ: {question}")
    print(f"A: {answer['answer']}")
    print(f"Cited: {answer['cited_doc_ids']}  coverage: "
          f"{answer['coverage']}  grounding: {answer['grounding']}  "
          f"tokens: {answer['tokens']}  cost: ${answer['cost_usd']}")


if __name__ == "__main__":
    main()
