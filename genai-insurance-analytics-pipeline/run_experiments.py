"""Run the experiments (A/B, diff-in-diff, ablation) and print results."""

import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genai_pipeline import analytics, experiments, ingest, seed
from genai_pipeline.analytics import CLAIMS_MART_SQL


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.join(base, "data")
    output_dir = os.path.join(base, "output")
    os.makedirs(output_dir, exist_ok=True)
    db_path = os.path.join(output_dir, "warehouse.db")
    if not os.path.exists(db_path):
        seed.generate(data_dir)
        ingest.ingest(data_dir, db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM claims_mart_view")]
    except sqlite3.OperationalError:
        conn.execute(f"CREATE VIEW claims_mart_view AS {CLAIMS_MART_SQL}")
        conn.commit()
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM claims_mart_view")]
    finally:
        conn.close()
    results = experiments.run_all(rows)
    text = experiments.render_report(results)
    with open(os.path.join(output_dir, "experiments_report.json"),
              "w") as fh:
        json.dump(results, fh, indent=2, sort_keys=True)
    with open(os.path.join(output_dir, "experiments_report.txt"),
              "w") as fh:
        fh.write(text)
    print(text)


if __name__ == "__main__":
    main()
