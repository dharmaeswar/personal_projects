import pytest

from ci_orchestrator.testfleet import (
    Drive, Testbed, TestFleet, generate_jenkins_job,
    render_jenkinsfile, helm_values)


def make_fleet():
    f = TestFleet()
    f.add_testbed(Testbed("tb-1", "santa-clara", "ctrl-1", ("nvme", "fw")))
    f.add_testbed(Testbed("tb-2", "santa-clara", "ctrl-2", ("nvme",)))
    f.add_testbed(Testbed("tb-3", "santa-clara", "ctrl-3", ("sata",),
                          state="offline"))
    for i in range(1, 5):
        f.add_drive(Drive(f"d{i}", "PX-7", 7.68, "fw-2.1", testbed_id="tb-1"))
    for i in range(5, 7):
        f.add_drive(Drive(f"d{i}", "PX-7", 3.84, "fw-2.0", testbed_id="tb-2"))
    f.add_drive(Drive("d7", "PX-7", 7.68, "fw-2.1", testbed_id="tb-3"))
    return f


def test_allocate_reserves_matching_drives_on_one_testbed():
    f = make_fleet()
    a = f.allocate("ci-job-42", 3, now=1000.0, min_capacity_tb=7.0,
                   firmware="fw-2.1")
    assert a is not None and a.testbed_id == "tb-1"
    assert a.drive_ids == ["d1", "d2", "d3"]
    assert f.summary()["by_state"]["reserved"] == 3
    assert f.summary()["owners"] == ["ci-job-42"]


def test_allocate_all_or_nothing():
    f = make_fleet()
    # 5 drives of fw-2.1 exist only split across tb-1 (4) + offline tb-3
    assert f.allocate("ci", 5, now=0.0, firmware="fw-2.1") is None
    assert f.summary()["by_state"]["reserved"] == 0


def test_offline_testbed_never_allocated():
    f = make_fleet()
    a = f.allocate("ci", 4, now=0.0)
    assert "d7" not in a.drive_ids


def test_start_release_and_quarantine_failed():
    f = make_fleet()
    a = f.allocate("ci", 2, now=0.0)
    f.start(a)
    assert f.summary()["by_state"]["running"] == 2
    f.release(a, failed_drive_ids=("d2",))
    s = f.summary()["by_state"]
    assert s["quarantined"] == 1 and s["available"] == 6  # incl. d7 on tb-3
    assert f.drives["d2"].owner == ""


def test_illegal_transition_raises():
    d = Drive("dx", "PX-7", 1.0, "fw", state="quarantined")
    with pytest.raises(ValueError):
        d.transition("running")
    with pytest.raises(ValueError):
        d.transition("bogus")


def test_expire_leases_frees_stuck_reservation():
    f = make_fleet()
    f.allocate("ci", 2, now=100.0, lease_seconds=60)
    assert f.expire_leases(now=150.0) == []
    assert f.expire_leases(now=161.0) == ["d1", "d2"]
    assert f.summary()["owners"] == []


def test_duplicate_ids_rejected():
    f = make_fleet()
    with pytest.raises(ValueError):
        f.add_drive(Drive("d1", "PX-7", 1.0, "fw"))
    with pytest.raises(ValueError):
        f.add_testbed(Testbed("tb-1", "x", "y"))


def test_ansible_inventory_excludes_sick_hosts():
    inv = make_fleet().render_ansible_inventory()
    assert "[testbeds_available]" in inv
    assert "ctrl-1" in inv and "ctrl-3" not in inv.split("# excluded")[0]
    assert "excluded (quarantined/offline): tb-3" in inv


def test_jenkins_job_generated_from_code_is_deterministic():
    job = generate_jenkins_job("fw-merge-gate",
                               ["Build", "Unit Test", "Testbed Run"],
                               ["fw", "nvme"])
    assert job == generate_jenkins_job("fw-merge-gate",
                                       ["Build", "Unit Test", "Testbed Run"],
                                       ["nvme", "fw"])
    text = render_jenkinsfile(job)
    assert "label 'fw && nvme'" in text
    assert "stage('Testbed Run')" in text
    assert "disableConcurrentBuilds()" in text
    with pytest.raises(ValueError):
        generate_jenkins_job("x", ["Build", "Build"], [])


def test_helm_values_require_pinned_tag():
    v = helm_values("testfleet-api", "1.4.2", replicas=3)
    assert v["image"]["tag"] == "1.4.2" and v["replicaCount"] == 3
    assert v["probes"]["readiness"] == "/ready"
    with pytest.raises(ValueError):
        helm_values("testfleet-api", "latest")
