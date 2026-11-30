"""Demo: full backup cycle — snapshot, mutate, restore to a point in time."""

from backup_engine.cli import run_demo


def main():
    report = run_demo()
    print("Distributed backup & point-in-time restore — demo")
    print(f"Snapshots taken: {report['snapshots_taken']}")
    for key in ("snapshot_1", "snapshot_2"):
        snap = report[key]
        print(f"  {snap['id']}: {snap['docs']} docs in {snap['chunks']} chunks at ts={snap['ts']}")
    restore = report["restore"]
    print(
        f"Restored to ts={restore['target_ts']} from {restore['snapshot_id']}: "
        f"{restore['entries_replayed']} oplog entries replayed, "
        f"{restore['docs_restored']} docs restored"
    )
    print(f"Integrity problems: {report['integrity_problems'] or 'none'}")


if __name__ == "__main__":
    main()
