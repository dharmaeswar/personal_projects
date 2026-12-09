"""FDE engagement demo: embed with a product team, ship a reference app,
evaluate it, and hand the reusable pattern back to the platform team.

Run from the project root:  python run_fde_demo.py
"""
from agent_platform.evaluation import EvalCase, OfflineSuite
from agent_platform.fde_kit import (
    ClientSdk,
    Engagement,
    Pattern,
    PatternLibrary,
    ReferenceApp,
)
from agent_platform.retrieval import RetrievalIndex

PASSAGES = [
    ("FDE-001", "Grounding answers in enterprise documents",
     "Ground agent answers in retrieved enterprise documents and cite "
     "the document id for every claim."),
    ("FDE-002", "Model API timeouts and retries",
     "Model API calls time out after 30 seconds and retry twice with "
     "backoff before failing the run."),
    ("FDE-003", "Evaluation gate before production",
     "An agent ships only when the offline evaluation pass rate reaches "
     "0.90 and p95 latency stays under 2000 milliseconds."),
    ("FDE-004", "Reusable retrieval pattern",
     "Chunk enterprise documents, rank passages by token overlap, and "
     "return the document id with every hit for citations."),
]


def main() -> None:
    engagement = Engagement(
        team="checkout",
        problem="product team needs an assistant that answers refund "
                "questions from enterprise policy documents",
        owner="fde-engineer",
    )
    print(f"Engagement with {engagement.team}: stage {engagement.stage}")
    engagement.advance()  # prototype
    app = ReferenceApp("builder-assistant", RetrievalIndex(PASSAGES))
    sdk = ClientSdk(app)
    for question in (
        "How do I ground agent answers in enterprise documents?",
        "What happens when a model API call times out?",
        "What is the weather on Mars?",
    ):
        result = sdk.ask(question)
        print(f"Q: {question}")
        print(f"  grounded={result['grounded']} answer: {result['answer'][:110]}")
    print(f"Grounded rate: {app.grounded_rate:.2f} over {app.asked} questions")

    engagement.advance()  # evaluate
    suite = OfflineSuite("builder-assistant", 1, [
        EvalCase("grounding", "How do I ground agent answers in enterprise documents?",
                 ["FDE-001", "cite"], "grounding"),
        EvalCase("timeouts", "What happens when a model API call times out?",
                 ["FDE-002", "30 seconds"], "reliability"),
        EvalCase("gate", "When can an agent ship to production?",
                 ["FDE-003", "0.90"], "evaluation"),
        EvalCase("pattern", "How does the reusable retrieval pattern work?",
                 ["FDE-004", "token overlap"], "patterns"),
    ])
    eval_result = suite.run(app.ask)
    print(f"Offline eval: {eval_result.passed}/{eval_result.passed + eval_result.failed} "
          f"passed, pass rate {eval_result.pass_rate:.2f}, "
          f"avg latency {eval_result.avg_latency_ms:.2f}ms")
    print("Readiness:", engagement.readiness(eval_result))

    engagement.advance()  # harden
    engagement.record_finding(
        "teams re-implement retrieval instead of reusing the platform index")
    engagement.record_finding(
        "unanswered questions need a no-evidence refusal, not a guess")
    library = PatternLibrary()
    library.register(Pattern(
        "grounded-answers", "retrieval",
        "cite a document id for every claim; refuse when no passage matches",
        "checkout"))
    library.promote("grounded-answers", "retrieval-sdk")
    print("Promoted pattern: grounded-answers -> retrieval-sdk")

    engagement.advance()  # handoff
    print("Handoff report:", engagement.handoff_report(library))
    print("Dashboard:", sdk.dashboard.summary())


if __name__ == "__main__":
    main()
