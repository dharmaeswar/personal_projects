"""End-to-end demo: data lineage from source systems to the reporting mart.

Seeds a lineage graph for the platform's own catalog datasets — members
and transactions feeding loan applications and a reporting mart — then
traces upstream/downstream and runs an impact analysis for a change to
a restricted column. Writes lineage_report.txt and lineage_report.json
next to this file.

All data is synthetic and seeded in code. No real company or customer
data appears anywhere, and nothing here touches a real lineage store.
"""

from __future__ import annotations

import json
import os
from typing import Dict

from governance.lineage import LineageGraph

HERE = os.path.dirname(os.path.abspath(__file__))

RESTRICTED_NODES = ["members.ssn", "loan_applications.ssn"]


def build_graph() -> LineageGraph:
    graph = LineageGraph()
    graph.add_edge("members.full_name", "loan_applications.full_name",
                   "ingest_members", "copy")
    graph.add_edge("members.ssn", "loan_applications.ssn",
                   "ingest_members", "copy")
    graph.add_edge("members.date_of_birth", "loan_applications.date_of_birth",
                   "ingest_members", "copy")
    graph.add_edge("transactions.account_number",
                   "loan_applications.account_number",
                   "join_transactions", "join on account_number")
    graph.add_edge("loan_applications.ssn", "reporting_mart.ssn_hash",
                   "build_mart", "hash")
    graph.add_edge("loan_applications.credit_score",
                   "reporting_mart.avg_credit_score",
                   "build_mart", "aggregate avg by state")
    graph.add_edge("loan_applications.full_name",
                   "reporting_mart.borrower_name",
                   "build_mart", "copy")
    graph.add_edge("support_tickets.account_number",
                   "reporting_mart.ticket_count",
                   "build_mart", "aggregate count by account")
    return graph


def build_demo() -> Dict[str, object]:
    graph = build_graph()
    impact = graph.impact("members.ssn", RESTRICTED_NODES)
    path = graph.path("members.ssn", "reporting_mart.ssn_hash")
    lines = ["Data lineage — members to reporting mart",
             f"nodes: {len(graph.nodes())}",
             f"edges: {len(graph.edges)}",
             f"upstream of reporting_mart.ssn_hash: "
             f"{', '.join(graph.upstream_of('reporting_mart.ssn_hash'))}",
             f"downstream of members.ssn: "
             f"{', '.join(graph.downstream_of('members.ssn'))}",
             f"path members.ssn -> reporting_mart.ssn_hash: "
             f"{' -> '.join(path)}",
             f"jobs on that path: "
             f"{', '.join(graph.jobs_between('members.ssn', 'reporting_mart.ssn_hash'))}",
             "",
             "Impact analysis — change members.ssn:",
             f"downstream nodes: {', '.join(impact['downstream_nodes'])}",
             f"downstream datasets: {', '.join(impact['downstream_datasets'])}",
             f"affected jobs: {', '.join(impact['affected_jobs'])}",
             f"restricted downstream: "
             f"{', '.join(impact['restricted_downstream']) or 'none'}",
             f"needs steward review: {impact['needs_steward_review']}",
             f"graph has cycle: {graph.has_cycle()}",
             ""]
    report = {
        "nodes": graph.nodes(),
        "edges": [{"upstream": e.upstream, "downstream": e.downstream,
                   "job": e.job, "transform": e.transform}
                  for e in graph.edges],
        "upstream_of_reporting_mart_ssn_hash":
            graph.upstream_of("reporting_mart.ssn_hash"),
        "downstream_of_members_ssn": graph.downstream_of("members.ssn"),
        "path_members_ssn_to_mart": path,
        "impact_members_ssn": impact,
        "has_cycle": graph.has_cycle(),
    }
    text = "\n".join(lines)
    with open(os.path.join(HERE, "lineage_report.txt"), "w") as fh:
        fh.write(text + "\n")
    with open(os.path.join(HERE, "lineage_report.json"), "w") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(text)
    return report


if __name__ == "__main__":
    build_demo()
