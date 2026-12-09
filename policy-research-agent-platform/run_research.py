#!/usr/bin/env python3
"""Run the policy research platform end to end.

Builds the synthetic corpus, runs three research tasks, ranks the
invention disclosures, scans the filing brief for compliance, and writes
policy_research_report.json / .txt next to this script.

Exits 1 when the compliance gate fails (a critical finding), so the run
can sit in a CI step. The demo data plants one personal email in a
disclosure note on purpose, so the committed report shows a FAIL gate
with the finding listed — the scan working as designed, not a bug.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from policy_research import (build_corpus, run_research_task,
                             rank_disclosures, sample_disclosures,
                             scan_brief, assemble_brief)
from policy_research.brief import render_text, render_json

QUESTIONS = [
    "What are the incident reporting duties for frontier AI models?",
    "What privacy duties apply to automated profiling of consumers?",
    "What are the disclosure duties for AI agents acting in commerce?",
]


def main():
    parser = argparse.ArgumentParser(description="Policy research agent platform")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    corpus = build_corpus()
    tasks = [run_research_task(corpus, q, seed=args.seed + i)
             for i, q in enumerate(QUESTIONS)]
    disclosures = sample_disclosures()
    ranked = rank_disclosures(disclosures)

    # The filing brief answers the first research question. Render a
    # provisional brief first so the compliance scan can read its text,
    # then assemble the final brief with the real scan verdict.
    provisional = assemble_brief(tasks[0], ranked,
                                 {"verdict": "PENDING", "findings": []})
    scan = scan_brief(render_text(provisional), disclosures)
    brief = assemble_brief(tasks[0], ranked, scan)

    report = {
        "seed": args.seed,
        "corpus_documents": len(corpus),
        "tasks": [
            {"question": t["question"], "status": t["status"],
             "citations": t["citations"],
             "obligations": len(t["obligations"]),
             "stalls": t["stalls"]} for t in tasks
        ],
        "inventions_ranked": [
            {"disclosure_id": d["disclosure_id"], "title": d["title"],
             "score": d["score"], "patent_candidate": d["patent_candidate"]}
            for d in ranked
        ],
        "patent_candidates": sum(1 for d in ranked if d["patent_candidate"]),
        "compliance": scan,
        "filing_brief": brief,
    }

    out_dir = Path(__file__).resolve().parent
    (out_dir / "policy_research_report.json").write_text(
        json.dumps(report, indent=2) + "\n")
    (out_dir / "policy_research_report.txt").write_text(render_text(brief))

    done = sum(1 for t in tasks if t["status"] == "complete")
    print(f"Corpus: {len(corpus)} documents")
    print(f"Research tasks: {done}/{len(tasks)} complete")
    for t in tasks:
        print(f"  - {t['question'][:60]}... -> {t['status']} "
              f"({len(t['citations'])} citations, {len(t['obligations'])} obligations)")
    print(f"Inventions ranked: {len(ranked)}, "
          f"patent candidates: {report['patent_candidates']}")
    for d in ranked:
        print(f"  - {d['disclosure_id']}: {d['title']} score {d['score']} "
              f"{'CANDIDATE' if d['patent_candidate'] else ''}")
    print(f"Compliance: {scan['verdict']} "
          f"({scan['critical_count']} critical findings)")
    for f in scan["findings"]:
        print(f"  - [{f['severity']}] {f['source']}: {f['detail']}")
    return 0 if scan["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
