"""Run the media knowledge layer pipeline end to end.

Usage: python run_pipeline.py
Writes knowledge_layer_report.txt in the project root.
"""

from media_knowledge.pipeline import run, render_report

if __name__ == "__main__":
    report = run()
    with open("knowledge_layer_report.txt", "w") as f:
        f.write(render_report(report))
    print(render_report(report))
