"""Entry point: run the full scripted POC demo end to end."""
from pathlib import Path

from lakehouse_poc_demo.demo import print_script, run_demo

if __name__ == "__main__":
    out_dir = Path(__file__).parent / "demo_data"
    result = run_demo(out_dir)
    script = print_script(result)
    print(script)
    (out_dir / "demo_report.md").write_text("# Lakehouse POC Demo Report\n\n```\n" + script + "```\n")
    print(f"Report written to {out_dir / 'demo_report.md'}")
