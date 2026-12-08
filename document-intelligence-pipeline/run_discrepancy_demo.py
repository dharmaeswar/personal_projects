"""Demo: discrepancy agent reconciles conflicts, scored vs expert decisions."""

from docintel.discrepancy import investigate
from docintel.expert_eval import build_expert_dataset, score_against_experts


def main():
    cases = build_expert_dataset()
    for i, case in enumerate(cases):
        verdict = investigate(case["field"], case["evidences"])
        print(f"case {i} {case['field']}: {verdict.decision} "
              f"chosen={verdict.chosen_value!r} review={verdict.needs_review}")
        for step in verdict.steps:
            print(f"    - {step}")
    report = score_against_experts(cases)
    print(f"expert agreement: {report['agreement']} "
          f"({report['agreed']}/{report['cases']})  "
          f"false auto-resolves: {report['false_auto_resolves']}  "
          f"review recall: {report['review_recall']}")
    if report["misses"]:
        print("misses:", report["misses"])


if __name__ == "__main__":
    main()
