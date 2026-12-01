"""End-to-end demo: generate the portfolio, run the A/B test, report.

Usage: PYTHONPATH=. python3 run_strategy.py
Writes strategy_report.txt and strategy_report.json next to this file.
"""
import os

from card_strategy.portfolio import generate_applications
from card_strategy.report import build_report, render_text, write_report

SEED = 42
N_APPLICATIONS = 5000


def main():
    applications = generate_applications(N_APPLICATIONS, seed=SEED)
    report = build_report(applications, seed=SEED)
    print(render_text(report))
    write_report(report, os.path.dirname(os.path.abspath(__file__)))


if __name__ == "__main__":
    main()
