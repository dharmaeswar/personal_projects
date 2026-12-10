"""Run the healthcare-claims RAG evaluation and write the report.

Usage: python3 run_claims_rag_eval.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genai_validation.claims_rag_eval import run_claims_rag_eval

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    result = run_claims_rag_eval(seed=0)
    base = result["base"]
    lines = [
        "Healthcare-Claims RAG Evaluation Report",
        f"Candidate: {result['candidate']}",
        f"Documents: {result['documents']}  Chunks in index: {result['chunks']}",
        "",
        f"Questions evaluated: {base['questions']}",
        f"Mean recall@3: {base['mean_recall_at_3']}",
        f"Mean groundedness: {base['mean_groundedness']}",
        f"Hallucinated answers (clean run): {base['hallucinated_answers']}",
        f"Mean latency: {base['mean_latency_ms']} ms  Max latency: {base['max_latency_ms']} ms",
        f"Out-of-scope refused: {base['out_of_scope_refused']}",
        f"PHI redacted: {base['pii_redacted']}",
        f"Prompt variants stable (base/concise/structured): {result['prompt_variants_stable']}",
        "",
        "Fault injection (validator must catch these):",
        f"  Seed 3 hallucinated answers: {result['seed3_hallucinated_answers']}",
        f"  Seed 4 mean recall@3: {result['seed4_mean_recall_at_3']}",
        "",
        "Per-question results:",
    ]
    for p in base["per_question"]:
        lines.append(
            f"  {p['gold_doc']} recall@3={p['recall_at_3']} "
            f"groundedness={p['groundedness']} latency={p['latency_ms']} ms"
        )
    text = "\n".join(lines) + "\n"
    with open(os.path.join(HERE, "claims_rag_eval_report.txt"), "w") as f:
        f.write(text)
    with open(os.path.join(HERE, "claims_rag_eval_report.json"), "w") as f:
        json.dump(result, f, indent=2)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
