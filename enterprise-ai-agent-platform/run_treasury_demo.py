"""Treasury Command Center demo: load Treasury positions, ask the
multi-agent Command Center three analyst questions, run the offline
evaluation gate, and print the GCP deployment descriptor.

Run from the project root:  python run_treasury_demo.py
"""
from agent_platform.evaluation import OfflineSuite
from agent_platform.treasury_kit import (
    POSITIONS,
    GcpDeployment,
    TreasuryCommandCenter,
    TreasuryDataPipeline,
    treasury_eval_cases,
)

QUESTIONS = [
    "What is our liquidity coverage ratio?",
    "How much funding do we have and is it within limits?",
    "What is the CET1 ratio against the buffer?",
]


def main() -> None:
    pipeline = TreasuryDataPipeline()
    report = pipeline.load(POSITIONS)
    print(f"Pipeline load: {report.rows_loaded}/{report.rows_in} rows, "
          f"load rate {report.load_rate}")
    print(f"LCR: {pipeline.liquidity_coverage_ratio() * 100:.1f}% | "
          f"CET1: {pipeline.cet1_ratio() * 100:.2f}% | "
          f"Funding: ${pipeline.total_usd('funding'):.1f}M")

    center = TreasuryCommandCenter(pipeline)
    for question in QUESTIONS:
        for answer in center.ask(question):
            print(f"\nQ: {question}\n{answer}")

    def agent_fn(prompt: str) -> tuple[str, float]:
        answers = center.ask(prompt)
        return " ".join(a.answer for a in answers), 0.0

    suite = OfflineSuite("treasury-command-center", 1, treasury_eval_cases())
    result = suite.run(agent_fn)
    print(f"\nOffline eval: {result.passed}/{result.passed + result.failed} "
          f"cases pass, pass rate {result.pass_rate}")

    deploy = GcpDeployment(project="schwab-treasury-demo")
    problems = deploy.validate()
    print(f"\nGCP deployment: {deploy.service} in {deploy.region}, "
          f"image {deploy.image}")
    print(f"Descriptor validation problems: {problems or 'none'}")
    print("CI pipeline:")
    for step in deploy.ci_pipeline():
        print(f"  - {step}")


if __name__ == "__main__":
    main()
