# P4 Packet Processing Simulator

A portfolio project for Cisco's **Software Engineer (Cisco 8000 / Silicon One)**
role (req 2028719). It builds the kind of component the role asks for: a
programmable packet-processing pipeline in the shape of a P4 data-plane
program — header parsing, match-action tables (L2 MAC forwarding, L3
longest-prefix-match routing, ordered ACL), a compiler-backend validation
pass that checks the program against a hardware resource budget, and a
Python test framework (pytest + a small test kit) that validates the
pipeline the way an SDK test suite would.

Built in Python (standard library only) as a working model of the design.
This is **not** real P4, not a real compiler backend, and not a Cisco
Silicon One SDK: it models the packet-processing, table, and validation
logic in portable Python so the logic can be built, tested, and reviewed
on any machine. All packets, addresses, and programs are synthetic
examples. Nothing here describes a real Cisco system, real customer
traffic, or a real production deployment.

## What it does

| Module | Role requirement it models |
|---|---|
| `dataplane/packet.py` | Packet model — Ethernet / IPv4 / TCP-UDP headers built from raw bytes, plus the per-packet metadata the pipeline carries |
| `dataplane/parser.py` | Header parser — extracts Ethernet, then IPv4, then TCP/UDP by protocol number; malformed frames are quarantined with a reason, never passed on |
| `dataplane/tables.py` | Match-action tables — L2 MAC learn/forward with a capacity limit, L3 longest-prefix-match routing, ordered first-match ACL (allow/deny, default deny) |
| `dataplane/pipeline.py` | Pipeline — parse → L2 → L3 → ACL → egress; every packet leaves a trace naming the table entry or rule that decided its fate; counters per outcome |
| `dataplane/compiler.py` | Compiler-backend validation — checks table sizes, stage count, duplicate stages, and unbound headers against a hardware budget before a program loads |
| `dataplane/testkit.py` | Python test framework — packet factories plus `expect_forward` / `expect_drop` / `expect_trace` helpers for SDK-style test cases |

## How to run

```bash
python3 -m pytest tests -q   # 32 tests
python3 run_demo.py          # validate a program, run 6 packets, print traces + counters
```

## Measured behaviour (demo run)

- Program `edge-router` passes validation against the default budget.
- 6 demo packets: web request forwarded (port 2 via the 10.0.1.0/24 route),
  SSH attempt dropped by ACL rule `block-ssh`, DNS lookup forwarded,
  TTL-1 packet dropped as ttl-expired, unrouted packet dropped as no-route,
  malformed frame quarantined as a parse error.
- Counters add up: every received packet is accounted for as forwarded,
  flooded, or dropped for a named reason.

## What is NOT claimed

- No P4 language experience, no Silicon One experience, and no production
  network-processor work. The README and the resume say "model" / "mirrors"
  where the code stands in for those systems.
- No real traffic, no real device, no kernel or driver code.
