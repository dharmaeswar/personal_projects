"""End-to-end pipeline tests, written with the test kit."""
from dataplane.pipeline import Pipeline
from dataplane.tables import AclTable, LpmTable
from dataplane.testkit import expect_drop, expect_forward, expect_trace, tcp_packet, udp_packet


def _pipeline() -> Pipeline:
    lpm = LpmTable()
    lpm.insert("10.0.0.0", 8, "10.0.0.254", 1)
    lpm.insert("10.0.1.0", 24, "10.0.1.254", 2)
    lpm.insert("0.0.0.0", 0, "192.168.0.1", 3)
    acl = AclTable()
    acl.add_rule("10.0.0.0", 8, 22, 6, "deny", "block-ssh")
    acl.add_rule("10.0.0.0", 8, 0, 0, "allow", "allow-lan")
    return Pipeline(lpm_table=lpm, acl_table=acl)


def test_tcp_packet_forwards_via_l3_route():
    pipe = _pipeline()
    expect_forward(pipe, tcp_packet(), 2, ingress_port=1)
    assert pipe.counters.summary()["flooded"] == 1  # L2 miss: flooded via L3 port


def test_l2_hit_forwards_to_learned_port():
    pipe = _pipeline()
    # First packet teaches the MAC table its source MAC on port 1; a packet
    # addressed to that MAC then takes the learned port, not the L3 route.
    # The second packet uses a different source MAC so it does not relearn.
    pipe.process(tcp_packet(), ingress_port=1)
    expect_forward(pipe, tcp_packet(src_mac="00:11:22:33:44:66",
                                    dst_mac="00:11:22:33:44:55"), 1, ingress_port=2)


def test_unknown_mac_floods_via_l3_port():
    pipe = _pipeline()
    pkt = pipe.process(tcp_packet(dst_mac="ff:ff:ff:ff:ff:ff"), ingress_port=1)
    assert not pkt.dropped
    assert pkt.egress_port == 2
    assert "flood" in pkt.trace[-1]


def test_acl_blocks_ssh_from_lan():
    pipe = _pipeline()
    expect_drop(pipe, tcp_packet(dst_port=22), "acl-deny: rule block-ssh")
    assert pipe.counters.summary()["dropped_acl"] == 1


def test_no_route_drops_packet():
    pipe = Pipeline(lpm_table=LpmTable(), acl_table=AclTable())
    expect_drop(pipe, tcp_packet(dst_ip="10.9.9.9"), "no-route")
    assert pipe.counters.summary()["dropped_no_route"] == 1


def test_ttl_expired_drops_packet():
    pipe = _pipeline()
    expect_drop(pipe, tcp_packet(ttl=1), "ttl-expired")
    assert pipe.counters.summary()["dropped_ttl"] == 1


def test_malformed_frame_quarantined_not_forwarded():
    pipe = _pipeline()
    pkt = pipe.process(b"\x00\x01\x02", ingress_port=1)
    assert pkt.dropped
    assert "parse-error" in pkt.drop_reason
    assert len(pipe.quarantine) == 1
    assert pipe.counters.summary()["dropped_parse"] == 1


def test_udp_dns_packet_forwards():
    pipe = _pipeline()
    expect_forward(pipe, udp_packet(), 2, ingress_port=1)


def test_trace_names_deciding_table_entries():
    pipe = _pipeline()
    line = expect_trace(pipe, tcp_packet(), "l3", ingress_port=1)
    assert "10.0.1.0/24" in line
    line = expect_trace(pipe, tcp_packet(dst_port=22), "acl", ingress_port=1)
    assert "block-ssh" in line


def test_counters_add_up_over_a_mixed_run():
    pipe = _pipeline()
    for raw in (tcp_packet(), tcp_packet(dst_port=22), tcp_packet(ttl=1),
                tcp_packet(dst_ip="10.9.9.9"), b"\x00\x01"):
        pipe.process(raw, ingress_port=1)
    counts = pipe.counters.summary()
    assert counts["received"] == 5
    assert counts["forwarded"] + counts["flooded"] + counts["dropped_acl"] \
        + counts["dropped_ttl"] + counts["dropped_no_route"] \
        + counts["dropped_parse"] == 5
