"""Demo: validate a small data-plane program, then run packets through it."""
from dataplane.compiler import Program, validate
from dataplane.pipeline import Pipeline
from dataplane.tables import AclTable, LpmTable
from dataplane.testkit import tcp_packet, udp_packet


def main() -> None:
    program = Program(name="edge-router",
                      actions=["forward", "drop", "flood", "learn"])
    result = validate(program)
    print(f"program {program.name!r}: {result}")
    if not result.ok:
        return

    lpm = LpmTable()
    print(lpm.insert("10.0.0.0", 8, "10.0.0.254", 1))
    print(lpm.insert("10.0.1.0", 24, "10.0.1.254", 2))
    # No default route: a packet outside 10.0.0.0/8 must drop as no-route.
    acl = AclTable()
    print(acl.add_rule("10.0.0.0", 8, 22, 6, "deny", "block-ssh"))
    print(acl.add_rule("10.0.0.0", 8, 0, 0, "allow", "allow-lan"))

    pipe = Pipeline(lpm_table=lpm, acl_table=acl)
    packets = [
        ("web request", tcp_packet()),
        ("ssh attempt", tcp_packet(dst_port=22)),
        ("dns lookup", udp_packet()),
        ("ttl expired", tcp_packet(ttl=1)),
        ("no route", tcp_packet(dst_ip="192.168.1.5")),
        ("malformed", b"\x00\x01\x02"),
    ]
    for label, raw in packets:
        pkt = pipe.process(raw, ingress_port=1)
        outcome = f"DROP ({pkt.drop_reason})" if pkt.dropped \
            else f"FORWARD port {pkt.egress_port}"
        print(f"{label}: {outcome}")
        for line in pkt.trace:
            print(f"    {line}")
    print("counters:", pipe.counters.summary())
    print(f"quarantined frames: {len(pipe.quarantine)}")


if __name__ == "__main__":
    main()
