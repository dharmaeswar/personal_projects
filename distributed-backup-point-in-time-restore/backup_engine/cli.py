"""Command-line interface for the backup engine.

Commands:
  demo      seed a store, snapshot it, mutate it, restore to a point in
            time, verify the result, and print a JSON report.
  snapshot  seed a store and print a snapshot summary as JSON.
  restore   seed a store, snapshot, mutate, then restore to a target
            timestamp and print the restore report as JSON.
  verify    seed a store, snapshot, and report any integrity problems.
  sync      run the desktop sync-client demo: placeholder tree, offline
            queue, conflict handling, and checksummed chunked uploads.

Everything is seeded and in-memory; the CLI demonstrates the backup
workflow end to end without a database server or network access.
"""

import argparse
import json
import sys

from backup_engine.agent import BackupAgent
from backup_engine.restore import restore_to_time
from backup_engine.store import DocumentStore
from backup_engine.sync_client import run_sync_demo
from backup_engine.verify import verify_backup


def seed_store(num_docs=50):
    """Build a deterministic seeded store: orders and customers collections."""
    store = DocumentStore()
    for i in range(num_docs):
        store.insert("orders", f"ord-{i:04d}", {
            "customer": f"cust-{i % 10:02d}",
            "amount": round(10.0 + (i * 7) % 500, 2),
            "status": "placed",
        })
    for i in range(10):
        store.insert("customers", f"cust-{i:02d}", {
            "name": f"Customer {i}",
            "region": ["us-east", "us-west", "eu-west"][i % 3],
        })
    return store


def mutate_store(store, num_updates=20, tag=""):
    """Apply a deterministic burst of updates, inserts, and deletes."""
    for i in range(num_updates):
        doc_id = f"ord-{i:04d}"
        if store.get("orders", doc_id) is not None:
            store.update("orders", doc_id, {"status": "shipped"})
    for i in range(5):
        store.insert("orders", f"ord-new-{tag}{i:02d}", {
            "customer": f"cust-{i:02d}",
            "amount": 99.99,
            "status": "placed",
        })
    if store.get("orders", "ord-0049") is not None:
        store.delete("orders", "ord-0049")
    return store


def run_demo(num_docs=50):
    """Full backup cycle; returns a dict report (also printed by main)."""
    agent = BackupAgent()
    store = seed_store(num_docs)
    snap1 = agent.take_snapshot(store, chunk_size=20)
    # Half of the first mutation burst, then capture the restore target so
    # the restore below actually replays oplog entries (not just a snapshot).
    for i in range(10):
        store.update("orders", f"ord-{i:04d}", {"status": "shipped"})
    mid_ts = store.clock
    mutate_store(store)
    snap2 = agent.take_snapshot(store, chunk_size=20)
    mutate_store(store, num_updates=5, tag="b")
    restored, report = restore_to_time([snap1, snap2], store.oplog, mid_ts)
    problems = verify_backup(snap2, store.oplog)
    return {
        "snapshots_taken": 2,
        "snapshot_1": {"id": snap1.snapshot_id, "docs": snap1.doc_count,
                       "chunks": snap1.chunk_count, "ts": snap1.created_ts},
        "snapshot_2": {"id": snap2.snapshot_id, "docs": snap2.doc_count,
                       "chunks": snap2.chunk_count, "ts": snap2.created_ts},
        "restore_target_ts": mid_ts,
        "restore": report,
        "restored_doc_count": restored.doc_count(),
        "integrity_problems": problems,
    }


def cmd_demo(args):
    print(json.dumps(run_demo(args.docs), indent=2))
    return 0


def cmd_snapshot(args):
    agent = BackupAgent()
    store = seed_store(args.docs)
    snap = agent.take_snapshot(store, chunk_size=args.chunk_size)
    print(json.dumps({
        "snapshot_id": snap.snapshot_id, "created_ts": snap.created_ts,
        "last_seq": snap.last_seq, "docs": snap.doc_count,
        "chunks": snap.chunk_count,
        "problems": agent.verify_snapshot(snap),
    }, indent=2))
    return 0


def cmd_restore(args):
    agent = BackupAgent()
    store = seed_store(args.docs)
    snap = agent.take_snapshot(store, chunk_size=20)
    mutate_store(store)
    target = store.clock
    mutate_store(store, num_updates=5, tag="b")
    restored, report = restore_to_time([snap], store.oplog, target)
    print(json.dumps({
        "restore": report, "restored_doc_count": restored.doc_count(),
    }, indent=2))
    return 0


def cmd_verify(args):
    agent = BackupAgent()
    store = seed_store(args.docs)
    snap = agent.take_snapshot(store, chunk_size=20)
    mutate_store(store)
    problems = verify_backup(snap, store.oplog)
    print(json.dumps({"snapshot_id": snap.snapshot_id, "problems": problems}, indent=2))
    return 0 if not problems else 1


def cmd_sync(args):
    print(json.dumps(run_sync_demo(args.files), indent=2))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="backup-engine",
                                     description="Distributed backup and point-in-time restore demo.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("demo", help="run the full backup/restore cycle")
    p.add_argument("--docs", type=int, default=50)
    p.set_defaults(func=cmd_demo)
    p = sub.add_parser("snapshot", help="take a snapshot of a seeded store")
    p.add_argument("--docs", type=int, default=50)
    p.add_argument("--chunk-size", type=int, default=20)
    p.set_defaults(func=cmd_snapshot)
    p = sub.add_parser("restore", help="restore a seeded store to a point in time")
    p.add_argument("--docs", type=int, default=50)
    p.set_defaults(func=cmd_restore)
    p = sub.add_parser("verify", help="verify a snapshot and oplog")
    p.add_argument("--docs", type=int, default=50)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("sync", help="run the desktop sync-client demo")
    p.add_argument("--files", type=int, default=200)
    p.set_defaults(func=cmd_sync)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
