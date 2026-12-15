"""Demo: run the full pipeline and print the two text reports."""

from run_pipeline import main


if __name__ == "__main__":
    ctx, report = main()
    print()
    print(open("output/pipeline_report.txt").read())
    print(open("output/ops_report.txt").read())
