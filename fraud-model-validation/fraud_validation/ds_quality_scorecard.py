"""Senior DS data-quality scorecard (synthetic, Dec 17 2026).

Scores a dataset on completeness, uniqueness, validity and freshness,
then turns failures into a stakeholder action list.
"""
from dataclasses import dataclass

@dataclass
class Check:
    name: str
    passed: int
    total: int
    @property
    def rate(self): return self.passed / self.total if self.total else 1.0

def scorecard(checks, threshold=0.99):
    rows = [{"name": c.name, "rate": round(c.rate, 4), "pass": c.rate >= threshold} for c in checks]
    overall = round(sum(r["rate"] for r in rows) / len(rows), 4) if rows else 1.0
    actions = [f"Fix {r['name']}: {r['rate']:.2%} below {threshold:.0%} gate" for r in rows if not r["pass"]]
    return {"overall": overall, "gate_pass": not actions, "checks": rows, "actions": actions}

def summary_lines(result):
    state = "ready for model training" if result["gate_pass"] else "not ready: fix actions first"
    return [f"Data quality {result['overall']:.2%} - {state}."] + result["actions"]
