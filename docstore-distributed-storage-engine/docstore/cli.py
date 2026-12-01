"""Demo CLI: run a full storage-engine story end to end.

Builds a 5-node, 3-zone cluster, provisions a collection, writes 200
documents, fails a node mid-flight to prove quorum reads still serve,
recovers and re-replicates, tiers cold data, compacts the WALs, and
prints a capacity report.

Usage:
    python -m docstore.cli demo [--docs N] [--nodes N]
"""

import argparse
import sys

from .cluster import Cluster
from .provisioning import Provisioner
from .resilience import check_health, failover_report, re_replicate
from .tiering import TierManager


def run_demo(num_docs: int = 200, num_nodes: int = 5) -> int:
    zones = {f"node-{i}": f"zone-{chr(ord('a') + i % 3)}" for i in range(num_nodes)}
    cluster = Cluster(list(zones), replication_factor=3, zones=zones)
    provisioner = Provisioner(cluster)
    provisioner.create_collection("rides")
    print(f"cluster: {num_nodes} nodes, RF=3, quorum={cluster.quorum}")

    for i in range(num_docs):
        provisioner.put("rides", f"ride-{i:04d}",
                        f'{{"rider": {i}, "fare_cents": {1000 + i}}}')
    print(f"wrote {num_docs} documents to collection 'rides'")

    # Mid-flight failure: one node dies, reads must still serve.
    cluster.fail_node("node-1")
    print("node-1 failed (simulated zone outage)")
    readable = failover_report(cluster)
    print(f"keys still readable under quorum: "
          f"{sum(readable.values())}/{len(readable)}")
    sample = provisioner.get("rides", "ride-0042")
    print(f"sample read during outage: ride-0042 -> {sample}")
    sick = check_health(cluster)
    print(f"under-replicated keys after failure: {len(sick)}")

    # Recover and restore the target replication factor.
    cluster.recover_node("node-1")
    repaired = re_replicate(cluster)
    print(f"node-1 recovered; re-replicated {repaired} keys")
    print(f"under-replicated keys after repair: {len(check_health(cluster))}")

    # Storage efficiency: tier cold data, compact the WALs.
    tiering = TierManager(cold_after_ticks=10)
    moved = tiering.sweep(cluster)
    compacted = tiering.compact_all(cluster)
    hot, cold = tiering.tier_counts(cluster)
    print(f"tiering: moved {moved} documents to cold tier "
          f"(hot={hot}, cold={cold}); compacted {compacted} WAL entries")

    # Scale-out: add a node and rebalance.
    added = provisioner.add_node("node-5", "zone-c")
    print(f"scaled out: added node-5, moved {added['keys_moved']} keys")

    report = provisioner.capacity_report()
    print(f"capacity: {report['live_nodes']}/{report['total_nodes']} nodes live, "
          f"{report['total_docs']} stored docs, {report['total_bytes']} bytes")
    for node_id, entry in sorted(report["nodes"].items()):
        print(f"  {node_id} [{entry['zone']}] up={entry['up']} "
              f"docs={entry['docs']} hot={entry['hot']} cold={entry['cold']} "
              f"bytes={entry['bytes']} wal={entry['wal_entries']}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="docstore",
                                     description="Docstore distributed storage engine demo")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="run the end-to-end demo")
    demo.add_argument("--docs", type=int, default=200)
    demo.add_argument("--nodes", type=int, default=5)
    args = parser.parse_args(argv)
    if args.command == "demo":
        return run_demo(num_docs=args.docs, num_nodes=args.nodes)
    return 2


if __name__ == "__main__":
    sys.exit(main())
