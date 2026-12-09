"""Filing brief: assemble a regulatory filing response from research output."""

import json


def assemble_brief(task, ranked_inventions, scan):
    """Build the brief dict from a completed research task."""
    top = [d for d in ranked_inventions if d["patent_candidate"]][:3]
    return {
        "question": task["question"],
        "status": task["status"],
        "citations": task["citations"],
        "obligations": task["obligations"],
        "by_jurisdiction": task["by_jurisdiction"],
        "patent_candidates": [
            {"disclosure_id": d["disclosure_id"], "title": d["title"],
             "score": d["score"]} for d in top
        ],
        "compliance_verdict": scan["verdict"],
        "compliance_findings": scan["findings"],
    }


def render_text(brief):
    """Plain-text rendering of the brief."""
    lines = [f"REGULATORY FILING BRIEF — {brief['question']}",
             f"Status: {brief['status']} | Compliance: {brief['compliance_verdict']}",
             "",
             "Citations:"]
    lines += [f"  - {c}" for c in brief["citations"]] or ["  (none)"]
    lines += ["", "Obligations identified:"]
    lines += [f"  - {o}" for o in brief["obligations"]] or ["  (none)"]
    lines += ["", "Jurisdictions:"]
    lines += [f"  - {j}: {n} document(s)" for j, n in
              sorted(brief["by_jurisdiction"].items())] or ["  (none)"]
    lines += ["", "Top patent candidates:"]
    lines += [f"  - {c['disclosure_id']}: {c['title']} (score {c['score']})"
              for c in brief["patent_candidates"]] or ["  (none)"]
    lines += ["", "Compliance findings:"]
    lines += [f"  - [{f['severity']}] {f['source']}: {f['detail']}"
              for f in brief["compliance_findings"]] or ["  (none)"]
    return "\n".join(lines) + "\n"


def render_json(brief):
    """JSON rendering of the brief."""
    return json.dumps(brief, indent=2) + "\n"
