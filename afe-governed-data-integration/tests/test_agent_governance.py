"""Tests for agent governance: least-privilege agent access, retention and
deletion evidence, the auditor evidence pack, and CI policy checks."""

from datetime import date

from afe_data.agent_governance import (
    AgentAccessControl,
    DeletionLog,
    EvidencePack,
    Grant,
    Identity,
    RetentionPolicy,
    ci_policy_check,
)


def _control_with_agent():
    control = AgentAccessControl()
    control.provision(Identity("agent-retrieval-1", "agent",
                               groups=("agents-read",), auth="oauth"))
    control.provision(Identity("dana", "human", groups=("data-engineering",), auth="sso"))
    return control


# --- agent access: deny by default, least privilege ---

def test_unknown_identity_is_denied_and_logged():
    control = AgentAccessControl()
    assert control.can_access("ghost", "client-positions", "internal", "analytics") is False
    assert len(control.log) == 1 and control.log[0].reason == "unknown identity"


def test_group_provisioning_grants_only_its_dataset_and_purpose():
    control = _control_with_agent()
    assert control.can_access("agent-retrieval-1", "client-positions", "internal", "retrieval") is True
    # Same agent, different purpose: no grant covers it.
    assert control.can_access("agent-retrieval-1", "client-positions", "internal", "pipeline") is False


def test_agent_cannot_read_restricted_raw_without_explicit_grant():
    control = _control_with_agent()
    control.grant(Grant("agent-retrieval-1", "client-positions", "retrieval", "restricted"))
    assert control.can_access("agent-retrieval-1", "client-positions", "restricted", "retrieval") is False


def test_agent_can_read_restricted_raw_only_with_explicit_allow():
    control = _control_with_agent()
    control.grant(Grant("agent-retrieval-1", "client-positions", "retrieval",
                        "restricted", allow_restricted_raw=True))
    assert control.can_access("agent-retrieval-1", "client-positions", "restricted", "retrieval") is True


def test_human_with_auditor_group_reads_restricted_for_audit():
    control = AgentAccessControl()
    control.provision(Identity("audrey", "human", groups=("auditors",), auth="sso"))
    assert control.can_access("audrey", "client-positions", "restricted", "audit") is True
    assert control.can_access("audrey", "client-positions", "restricted", "analytics") is False


def test_every_decision_is_logged_including_denials():
    control = _control_with_agent()
    control.can_access("agent-retrieval-1", "client-positions", "internal", "retrieval")
    control.can_access("agent-retrieval-1", "client-positions", "internal", "pipeline")
    assert len(control.log) == 2
    assert [d.allowed for d in control.log] == [True, False]
    assert len(control.denied()) == 1


# --- retention and deletion ---

def test_retention_windows_differ_by_sensitivity():
    policy = RetentionPolicy()
    stored = date(2025, 12, 1)
    today = date(2026, 12, 2)  # 366 days later: past the 365-day restricted window
    assert policy.due_for_deletion("restricted", stored, today) is True   # 365 days
    assert policy.due_for_deletion("internal", stored, today) is False    # 1825 days
    assert policy.due_for_deletion("public", stored, today) is False      # 2555 days


def test_deletion_receipt_fails_when_a_store_still_holds_the_record():
    log = DeletionLog()
    receipt = log.request_deletion("DEL-1", "P-1001", {
        "warehouse": set(), "feature-store": {"P-1001"}, "retrieval-index": set()})
    assert receipt.complete is False
    assert receipt.stores_confirmed == {
        "warehouse": True, "feature-store": False, "retrieval-index": True}


def test_deletion_receipt_passes_when_every_store_confirms():
    log = DeletionLog()
    receipt = log.request_deletion("DEL-2", "P-1002", {
        "warehouse": set(), "feature-store": set(), "retrieval-index": set()})
    assert receipt.complete is True


# --- evidence pack ---

def _pack(lineage_missing=False, receipt_complete=True):
    log = DeletionLog()
    receipt = log.request_deletion("DEL-1", "P-1001", {
        "warehouse": set() if receipt_complete else {"P-1001"}})
    control = _control_with_agent()
    control.can_access("agent-retrieval-1", "client-positions", "internal", "retrieval")
    published = ["P-1001", "P-1002"]
    lineage = ["P-1001"] if lineage_missing else ["P-1001", "P-1002"]
    return EvidencePack(
        {"position_id": "internal", "tax_id": "restricted"},
        control.log, lineage, published, [receipt])


def test_evidence_pack_passes_on_complete_controls():
    assert _pack().all_passed() is True


def test_evidence_pack_fails_when_lineage_is_missing_a_row():
    pack = _pack(lineage_missing=True)
    assert pack.all_passed() is False
    failed = [c for c in pack.verify() if not c.passed]
    assert [c.name for c in failed] == ["lineage-complete"]
    assert "P-1002" in failed[0].detail


def test_evidence_pack_fails_on_incomplete_deletion_receipt():
    pack = _pack(receipt_complete=False)
    assert pack.all_passed() is False
    failed = [c for c in pack.verify() if not c.passed]
    assert [c.name for c in failed] == ["deletion-receipts-complete"]


def test_evidence_pack_flags_unclassified_columns():
    pack = EvidencePack({"position_id": "internal", "mystery_col": ""},
                        [], [], [], [])
    failed = [c for c in pack.verify() if not c.passed]
    assert "classification-coverage" in [c.name for c in failed]


# --- CI policy check ---

def test_ci_check_passes_a_fully_governed_change():
    grants = [Grant("agent-retrieval-1", "client-positions", "retrieval", "internal")]
    assert ci_policy_check({"tax_id": "restricted"}, {"tax_id"},
                           [Identity("agent-retrieval-1", "agent")], grants,
                           ["client-positions"]) == []


def test_ci_check_flags_unmasked_restricted_column():
    violations = ci_policy_check({"tax_id": "restricted", "email": "restricted"}, {"tax_id"},
                                 [], [], [])
    assert violations == ["restricted column 'email' has no masking rule"]


def test_ci_check_flags_agent_without_a_grant():
    violations = ci_policy_check({}, set(),
                                 [Identity("agent-new", "agent")], [], [])
    assert violations == ["identity 'agent-new' (agent) has no grant"]


def test_ci_check_flags_dataset_with_no_grant():
    violations = ci_policy_check({}, set(), [], [], ["new-dataset"])
    assert violations == ["dataset 'new-dataset' has no grant backing it — access is undefined"]
