import pytest

from rhel_ops.ansible import Playbook, Task, PlaybookError


def build_playbook():
    pb = Playbook(
        "rhel8-baseline",
        host_groups={"all": ["h-1", "h-2"], "web": ["h-1"]},
        handlers=["restart sshd"])
    pb.add_task(Task("Install patches", "dnf", "all",
                     {"name": "*", "state": "latest"}))
    pb.add_task(Task("Harden sshd", "template", "all",
                     {"src": "sshd_config.j2",
                      "dest": "/etc/ssh/sshd_config"},
                     notify="restart sshd"))
    pb.add_task(Task("Ensure chronyd", "service", "web",
                     {"name": "chronyd", "state": "started"}))
    return pb


def test_valid_playbook_passes_validation():
    assert build_playbook().validate() == []


def test_unknown_module_rejected():
    with pytest.raises(PlaybookError, match="unknown module"):
        Task("Bad", "yum", "all", {"name": "x"})


def test_unknown_group_flagged():
    pb = build_playbook()
    pb.add_task(Task("Orphan", "command", "db", {"cmd": "uptime"}))
    problems = pb.validate()
    assert any("unknown group 'db'" in p for p in problems)


def test_missing_handler_flagged():
    pb = build_playbook()
    pb.add_task(Task("Notify ghost", "service", "all",
                     {"name": "x"}, notify="restart ghost"))
    problems = pb.validate()
    assert any("missing handler 'restart ghost'" in p for p in problems)


def test_dnf_without_package_flagged():
    pb = build_playbook()
    pb.add_task(Task("No package", "dnf", "all", {"state": "latest"}))
    problems = pb.validate()
    assert any("needs a package name" in p for p in problems)


def test_first_run_changes_second_run_idempotent():
    pb = build_playbook()
    changed, results = pb.run("h-1")
    assert changed == 3
    assert all(status == "changed" for _, status in results)
    changed2, results2 = pb.run("h-1")
    assert changed2 == 0
    assert all(status == "ok" for _, status in results2)


def test_group_scoping_limits_tasks():
    pb = build_playbook()
    changed, results = pb.run("h-2")  # h-2 is in "all" only, not "web"
    assert changed == 2
    assert [name for name, _ in results] == [
        "Install patches", "Harden sshd"]


def test_unknown_host_rejected():
    pb = build_playbook()
    with pytest.raises(PlaybookError, match="in no group"):
        pb.run("h-99")


def test_unknown_group_lookup():
    pb = build_playbook()
    with pytest.raises(PlaybookError, match="unknown group"):
        pb.hosts_in_group("db")
