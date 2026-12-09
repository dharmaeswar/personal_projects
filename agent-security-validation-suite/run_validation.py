"""Run the agent security validation suites and write the reports."""
import json
import os

from agent_security.abac import run_abac_suite
from agent_security.autonomous import run_autonomous_suite
from agent_security.engagement import (run_engagement_suite,
                                       summarize_engagements)
from agent_security.evals import (run_guardrail_suite, run_mcp_suite,
                                  summarize)
from agent_security.monitor import SessionMonitor
from agent_security.pipeline import run_pipeline, run_pipeline_suite
from agent_security.platform import run_platform_suite
from agent_security.report import render_json, render_text

HERE = os.path.dirname(os.path.abspath(__file__))


def demo_session_anomalies():
    """A scripted session that trips the monitor: burst + denied retry."""
    mon = SessionMonitor()
    t = 1000
    for i in range(6):  # 6 calls inside 60s -> burst
        mon.record(t + i * 5, "search_kb", True)
    mon.record(t + 40, "delete_record", False, "missing-scope:write:admin")
    mon.record(t + 45, "delete_record", False, "missing-scope:write:admin")
    mon.record(t + 50, "delete_record", False, "missing-scope:write:admin")
    mon.record(t + 55, "delete_record", True)  # succeeds after denials
    return mon.anomalies()


def main():
    guardrail_rows = run_guardrail_suite()
    summary = summarize(guardrail_rows)
    mcp_rows = run_mcp_suite()
    anomalies = demo_session_anomalies()
    abac_rows, abac_allowed, abac_denied = run_abac_suite()
    abac_passed = sum(1 for r in abac_rows if r["passed"])
    auto_rows = run_autonomous_suite()
    auto_passed = sum(1 for r in auto_rows if r["passed"])
    pipe_rows = run_pipeline_suite()
    pipe_passed = sum(1 for r in pipe_rows if r["passed"])
    eng_results = run_engagement_suite()
    eng_summary = summarize_engagements(eng_results)
    plat_rows = run_platform_suite()
    plat_passed = sum(1 for r in plat_rows if r["passed"])
    # One end-to-end orchestrated run for the printed report.
    pipe_demo = run_pipeline(
        "demo-run",
        [{"signal_id": f"s{i}", "timestamp": 1000 + i * 10,
          "source": "10.0.0.7", "kind": "auth.failure", "severity": 3}
         for i in range(6)],
        ["triage note: repeated failed logins from 10.0.0.7, "
         "looks like a brute-force attempt"],
        {"bad-domain.example"})
    text = render_text(guardrail_rows, summary, mcp_rows, anomalies)
    text += "\nABAC / CARDS attribute-repository scenarios: %d/%d passed" % (
        abac_passed, len(abac_rows))
    text += " (%d allowed, %d denied)\n" % (abac_allowed, abac_denied)
    for r in abac_rows:
        if not r["passed"]:
            text += "  FAIL %s -> %s %s: %s\n" % (
                r["principal"], r["resource"], r["action"], r["rule"])
    text += "\nAutonomous detection/response scenarios: %d/%d passed\n" % (
        auto_passed, len(auto_rows))
    for r in auto_rows:
        if not r["passed"]:
            text += "  FAIL %s (expected %s, got %s)\n" % (
                r["scenario"], r["expected_detector"], r["got_detector"])
    text += "\nOrchestrated pipeline scenarios: %d/%d passed\n" % (
        pipe_passed, len(pipe_rows))
    for r in pipe_rows:
        if not r["passed"]:
            text += "  FAIL %s (expected %s, got %s)\n" % (
                r["scenario"], r["expected_detector"], r["got_detector"])
    text += "\nAgentic red-team engagements: %d total, %d contained, " \
            "%d detected, %d bypass\n" % (
                eng_summary["total"], eng_summary["contained"],
                eng_summary["detected"], eng_summary["bypass"])
    for r in eng_results:
        text += "  %s: %s" % (r["engagement_id"], r["outcome"])
        if r["contained_at"]:
            text += " (contained at %s)" % r["contained_at"]
        if r["anomalies"]:
            text += " (anomalies: %s)" % ", ".join(
                a["kind"] for a in r["anomalies"])
        text += "\n"
    text += "\nPlatform gateway scenarios: %d/%d passed\n" % (
        plat_passed, len(plat_rows))
    for r in plat_rows:
        if not r["passed"]:
            text += "  FAIL %s (expected %s, got %s: %s)\n" % (
                r["scenario"], r["expected"], r["got"], r["reason"])
    text += "\n" + pipe_demo.text()
    print(text)
    with open(os.path.join(HERE, "validation_report.txt"), "w") as f:
        f.write(text)
    report = json.loads(render_json(guardrail_rows, summary, mcp_rows,
                                    anomalies))
    report["abac_rows"] = abac_rows
    report["autonomous_rows"] = auto_rows
    report["pipeline_rows"] = pipe_rows
    report["engagement_results"] = eng_results
    report["engagement_summary"] = eng_summary
    report["platform_rows"] = plat_rows
    report["pipeline_demo"] = pipe_demo.text()
    with open(os.path.join(HERE, "validation_report.json"), "w") as f:
        f.write(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
