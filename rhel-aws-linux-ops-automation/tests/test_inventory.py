import pytest

from rhel_ops.inventory import FleetInventory, Server


def make_server(hostname="rhel8-app-01", **over):
    kw = dict(hostname=hostname, environment="prod", rhel_version="8",
              region="us-east-1", availability_zone="us-east-1a",
              instance_type="m6i.large")
    kw.update(over)
    return Server(**kw)


def test_add_and_get():
    fleet = FleetInventory()
    fleet.add(make_server())
    assert fleet.get("rhel8-app-01").instance_type == "m6i.large"
    assert fleet.count() == 1


def test_duplicate_hostname_rejected():
    fleet = FleetInventory()
    fleet.add(make_server())
    with pytest.raises(ValueError, match="duplicate"):
        fleet.add(make_server())


def test_unknown_server_raises():
    fleet = FleetInventory()
    with pytest.raises(KeyError):
        fleet.get("nope-01")


def test_non_rhel8_rejected():
    with pytest.raises(ValueError, match="RHEL 8 only"):
        make_server(rhel_version="9")


def test_bad_environment_rejected():
    with pytest.raises(ValueError, match="unknown environment"):
        make_server(environment="qa")


def test_legal_transition():
    fleet = FleetInventory()
    fleet.add(make_server())
    fleet.transition("rhel8-app-01", "active")
    assert fleet.get("rhel8-app-01").state == "active"


def test_illegal_transition_rejected():
    fleet = FleetInventory()
    fleet.add(make_server())
    with pytest.raises(ValueError, match="illegal transition"):
        fleet.transition("rhel8-app-01", "maintenance")


def test_decommissioned_is_terminal():
    fleet = FleetInventory()
    fleet.add(make_server())
    fleet.transition("rhel8-app-01", "decommissioned")
    with pytest.raises(ValueError, match="illegal transition"):
        fleet.transition("rhel8-app-01", "active")


def test_list_by_env_and_state():
    fleet = FleetInventory()
    fleet.add(make_server("a-01", environment="prod"))
    fleet.add(make_server("a-02", environment="staging"))
    fleet.transition("a-01", "active")
    assert [s.hostname for s in fleet.list_by_env("prod")] == ["a-01"]
    assert [s.hostname for s in fleet.active_servers()] == ["a-01"]
    assert len(fleet.list_by_state("provisioned")) == 1
