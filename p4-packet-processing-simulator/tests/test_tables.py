"""Tests for the match-action tables."""
import pytest

from dataplane.packet import ipv4_bytes, mac_bytes
from dataplane.tables import AclTable, LpmTable, MacTable, TableFullError


def test_mac_learn_and_lookup():
    table = MacTable(capacity=4)
    assert table.learn(mac_bytes("aa:bb:cc:dd:ee:ff"), 2).startswith("mac-learn")
    assert table.lookup(mac_bytes("aa:bb:cc:dd:ee:ff")) == 2
    assert table.lookup(mac_bytes("00:00:00:00:00:01")) is None


def test_mac_table_full_rejects_new_entry():
    table = MacTable(capacity=1)
    table.learn(mac_bytes("aa:bb:cc:dd:ee:01"), 1)
    with pytest.raises(TableFullError, match="MAC table full"):
        table.learn(mac_bytes("aa:bb:cc:dd:ee:02"), 2)


def test_mac_update_existing_entry_allowed_when_full():
    table = MacTable(capacity=1)
    table.learn(mac_bytes("aa:bb:cc:dd:ee:01"), 1)
    table.learn(mac_bytes("aa:bb:cc:dd:ee:01"), 3)
    assert table.lookup(mac_bytes("aa:bb:cc:dd:ee:01")) == 3


def test_lpm_longest_prefix_wins():
    table = LpmTable()
    table.insert("10.0.0.0", 8, "10.0.0.254", 1)
    table.insert("10.0.1.0", 24, "10.0.1.254", 2)
    table.insert("0.0.0.0", 0, "192.168.0.1", 3)
    nh, port, prefix = table.lookup(ipv4_bytes("10.0.1.10"))
    assert (nh, port) == ("10.0.1.254", 2)
    assert prefix == "10.0.1.0/24"
    nh, port, prefix = table.lookup(ipv4_bytes("10.0.2.5"))
    assert (nh, port) == ("10.0.0.254", 1)
    assert prefix == "10.0.0.0/8"
    nh, port, prefix = table.lookup(ipv4_bytes("8.8.8.8"))
    assert (nh, port) == ("192.168.0.1", 3)


def test_lpm_no_route_returns_none():
    table = LpmTable()
    table.insert("10.0.0.0", 8, "10.0.0.254", 1)
    assert table.lookup(ipv4_bytes("192.168.1.1")) is None


def test_acl_first_match_wins():
    acl = AclTable()
    acl.add_rule("10.0.0.0", 8, 22, 6, "deny", "block-ssh")
    acl.add_rule("10.0.0.0", 8, 0, 0, "allow", "allow-lan")
    assert acl.check(ipv4_bytes("10.0.0.5"), 22, 6) == ("deny", "block-ssh")
    assert acl.check(ipv4_bytes("10.0.0.5"), 80, 6) == ("allow", "allow-lan")
    assert acl.check(ipv4_bytes("192.168.1.1"), 80, 6) == ("deny", "default-deny")


def test_acl_bad_action_rejected():
    acl = AclTable()
    with pytest.raises(ValueError, match="bad ACL action"):
        acl.add_rule("10.0.0.0", 8, 80, 6, "log", "bad-rule")
