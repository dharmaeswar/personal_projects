"""Tests for the AT&T update: desktop flows, governance, HVD, connectivity, Copilot agents."""

import pytest

from bizhub.connectivity import Dashboard, DataverseStore, build_demo_store
from bizhub.copilot_agents import CopilotAgent
from bizhub.desktop_flows import DesktopFlow, build_invoice_flow
from bizhub.governance import DeploymentPipeline, Environment, Gateway, GovernanceError
from bizhub.virtual_desktops import (
    DesktopPool,
    package_executable,
    install_package_on_machine,
)


# --- Desktop flows ---

def test_invoice_flow_completes_and_extracts_total():
    flow = build_invoice_flow()
    result = flow.run("run-1", inputs={"account_id": "AC-1042"})
    assert result["status"] == "COMPLETED"
    assert result["extracted"]["total"] == "1840.50"
    assert result["steps_run"] == 5


def test_flow_is_idempotent_on_run_key():
    flow = build_invoice_flow()
    first = flow.run("run-1", inputs={"account_id": "AC-1042"})
    second = flow.run("run-1", inputs={"account_id": "AC-9999"})
    assert second is first
    assert len(flow.run_log) == 5  # no second execution


def test_flow_fails_on_unknown_control():
    flow = DesktopFlow(
        "bad-flow", "crm",
        [{"kind": "click", "name": "click missing", "control": "nope"}],
    )
    result = flow.run("run-9")
    assert result["status"] == "FAILED"
    assert "nope" in result["failed_step"]


def test_flaky_step_retries_then_succeeds():
    flow = DesktopFlow(
        "flaky-flow", "crm",
        [{"kind": "flaky", "name": "unstable step", "succeed_on_attempt": 3}],
    )
    result = flow.run("run-2")
    assert result["status"] == "COMPLETED"
    assert "attempt 3" in flow.run_log[0]["detail"]


def test_condition_takes_else_branch_on_mismatch():
    flow = DesktopFlow(
        "cond-flow", "billing-portal",
        [
            {"kind": "extract", "name": "read total", "control": "invoice_total", "as": "total"},
            {"kind": "condition", "name": "check", "field": "total", "equals": "9999.99"},
        ],
    )
    result = flow.run("run-3")
    assert result["status"] == "COMPLETED"
    assert "else branch" in flow.run_log[1]["detail"]


# --- Governance ---

def test_dlp_blocks_a_blocked_connector():
    env = Environment("prod", "prod", owner="admin-team")
    ok, reason = env.check_flow(["dataverse", "twitter"])
    assert not ok
    assert "twitter" in reason


def test_dlp_allows_clean_connectors():
    env = Environment("prod", "prod", owner="admin-team")
    ok, _ = env.check_flow(["dataverse", "sharepoint"])
    assert ok


def test_only_admin_may_change_dlp():
    env = Environment("dev", "dev", owner="admin-team")
    env.add_member("amy", "maker")
    with pytest.raises(GovernanceError):
        env.set_dlp("amy", ["twitter"])
    env.add_member("boss", "admin")
    assert env.set_dlp("boss", ["twitter", "public-webhook"]) == ["public-webhook", "twitter"]


def test_rbac_viewer_cannot_run_flow():
    env = Environment("prod", "prod", owner="admin-team")
    env.add_member("sam", "viewer")
    assert not env.can("sam", "run_flow")
    assert env.can("sam", "view")
    assert not env.can("ghost", "view")


def test_pipeline_promotes_dev_to_test_without_approval():
    pipe = DeploymentPipeline("invoice-automation")
    assert pipe.promote("amy", "maker") == "test"


def test_pipeline_prod_promotion_needs_admin():
    pipe = DeploymentPipeline("invoice-automation")
    pipe.promote("amy", "maker")
    with pytest.raises(GovernanceError):
        pipe.promote("amy", "maker")
    assert pipe.promote("boss", "admin") == "prod"
    assert pipe.approvals == [("prod", "boss")]


def test_gateway_routes_allowed_connector_and_blocks_dlp():
    env = Environment("prod", "prod", owner="admin-team")
    gw = Gateway("onprem-gw-01")
    ok, detail = gw.route("dataverse", env)
    assert ok and "onprem-gw-01" in detail
    ok, reason = gw.route("twitter", env)
    assert not ok and "DLP" in reason


# --- Virtual desktops ---

def test_pool_provisions_and_registers_machines():
    pool = DesktopPool("pad-pool", image="win11-pad-2.4")
    ids = pool.provision(2)
    assert ids == ["pad-pool-001", "pad-pool-002"]
    assert pool.registration_failures() == []
    assert all(m.status == "ready" for m in pool.machines.values())


def test_disk_check_warns_below_threshold():
    pool = DesktopPool("pad-pool", image="win11-pad-2.4")
    (mid,) = pool.provision(1, disk_gb=30)
    machine = pool.machines[mid]
    machine.disk_used_gb = 15
    verdict, _ = machine.check_disk(warn_below_gb=20)
    assert verdict == "WARN"
    machine.disk_used_gb = 30
    verdict, _ = machine.check_disk()
    assert verdict == "FULL"


def test_package_and_install_on_machine():
    pool = DesktopPool("pad-pool", image="win11-pad-2.4")
    (mid,) = pool.provision(1)
    machine = pool.machines[mid]
    pkg = package_executable("pad-runtime", "2.4.1", "fake-binary-bytes")
    assert pkg["test"] == "PASS"
    assert len(pkg["sha256"]) == 64
    ok, detail = install_package_on_machine(machine, pkg)
    assert ok
    assert machine.installed["pad-runtime"] == "2.4.1"
    assert "installed" in detail


def test_package_rejects_bad_version_and_empty_content():
    with pytest.raises(Exception):
        package_executable("pad-runtime", "241", "bytes")
    pkg = package_executable("pad-runtime", "2.4.1", "   ")
    assert pkg["test"].startswith("FAIL")


def test_install_fails_when_disk_too_small():
    pool = DesktopPool("pad-pool", image="win11-pad-2.4")
    (mid,) = pool.provision(1, disk_gb=4)
    machine = pool.machines[mid]
    pkg = package_executable("pad-runtime", "2.4.1", "bytes", min_disk_gb=5)
    ok, reason = install_package_on_machine(machine, pkg)
    assert not ok and "free" in reason


# --- Connectivity / dashboard ---

def test_dataverse_insert_query_update():
    store = DataverseStore()
    store.create_table("cases", ["status", "owner"])
    store.insert("cases", "c-1", {"status": "open", "owner": "ops"})
    store.insert("cases", "c-2", {"status": "closed", "owner": "ops"})
    assert len(store.query("cases", where={"status": "open"})) == 1
    store.update("cases", "c-1", {"status": "closed"})
    assert len(store.query("cases", where={"status": "closed"})) == 2
    with pytest.raises(ValueError):
        store.insert("cases", "c-3", {"status": "open", "bogus": 1})


def test_dashboard_summary_counts():
    store = build_demo_store()
    summary = Dashboard(store).summary()
    assert summary["total_runs"] == 5
    assert summary["completed"] == 4
    assert summary["failed"] == 1
    assert summary["success_rate"] == 80.0
    assert summary["by_flow"]["invoice-submission"]["failed"] == 1
    assert summary["avg_duration_s"] == 54.0


def test_dashboard_top_failures():
    store = build_demo_store()
    failures = Dashboard(store).top_failures()
    assert len(failures) == 1
    assert failures[0]["flow"] == "invoice-submission"


# --- Copilot agents ---

def test_copilot_answers_known_intent():
    agent = CopilotAgent()
    turn = agent.reply("My flow failed again this morning")
    assert turn["intent"] == "flow_failed"
    assert not turn["escalated"]
    assert "run history" in turn["answer"]


def test_copilot_escalates_unknown_and_human_requests():
    agent = CopilotAgent()
    turn = agent.reply("Can I speak to a human about my refund?")
    assert turn["escalated"]
    turn2 = agent.reply("What is the weather on Mars?")
    assert turn2["escalated"] and turn2["intent"] is None
    assert agent.escalation_rate() == 100.0


def test_copilot_password_intent():
    agent = CopilotAgent()
    turn = agent.reply("I am locked out, I need a password reset")
    assert turn["intent"] == "reset_password"
    assert not turn["escalated"]
