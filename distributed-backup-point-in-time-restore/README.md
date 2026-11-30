# Distributed Backup & Point-in-Time Restore

A backup-agent engine in the shape of the MongoDB Backup Atlas Core team:
an agent takes checksummed full snapshots of a document store, streams the
operation log (oplog) after each snapshot, and restores the data to any
point in time by loading the newest snapshot at or before the target and
replaying the log up to it. Retention prunes old snapshots and the log
entries they already cover; verification checks chunk checksums, log
sequence continuity, and timestamp order before a restore is trusted.

Built as the role project for MongoDB — Senior Software Engineer, Backup
Atlas Core (Req 1273425615). All data is seeded and synthetic. The code is
Python (standard library only); the production Backup Agent is Go and the
server-side infrastructure is Java, so this project demonstrates the backup
semantics — snapshots, oplog replay, checksums, retention — not the
production languages or MongoDB internals.

## Layout

- `backup_engine/store.py` — versioned document store with a checksummed oplog
- `backup_engine/agent.py` — snapshot capture (chunked, SHA-256 per chunk) and oplog streaming
- `backup_engine/restore.py` — point-in-time restore: snapshot + oplog replay
- `backup_engine/retention.py` — snapshot and oplog pruning
- `backup_engine/verify.py` — integrity checks for snapshots and the oplog
- `backup_engine/cli.py` — `demo`, `snapshot`, `restore`, `verify` commands
- `tests/` — pytest suite (53 tests)

## How to run

```bash
pip install -r requirements.txt   # pytest only; app code is stdlib-only
python -m pytest tests/ -q        # 53 tests
python run_demo.py
python -m backup_engine.cli demo
python -m backup_engine.cli snapshot --docs 50 --chunk-size 20
python -m backup_engine.cli restore --docs 50
python -m backup_engine.cli verify --docs 50
```

## How it works

1. **Snapshot** — the agent serializes the store into chunks of up to
   `chunk_size` documents; each chunk carries a SHA-256 over its canonical
   JSON, and the snapshot records the log position (`last_seq`) it covers.
2. **Oplog streaming** — after a snapshot, the agent streams entries with
   `seq > last_seq`, verifying each entry's checksum as it goes and
   stopping loudly on the first corrupt entry.
3. **Point-in-time restore** — pick the newest snapshot with
   `created_ts <= target_ts`, load it, then replay oplog entries with
   `seq > snapshot.last_seq` and `ts <= target_ts` in sequence order.
   Restoring before the first snapshot raises an error instead of
   returning partial data.
4. **Retention** — keep the newest N snapshots; drop oplog entries at or
   before the oldest kept snapshot's `last_seq`, since they are already
   inside a snapshot.
5. **Verification** — before a restore is trusted, chunk checksums,
   document counts, oplog sequence continuity, entry checksums, and
   timestamp monotonicity are all checked and reported as plain problems.

## Honest limits

- In-memory, single-process, synthetic data — not a scaled-out service and
  not a MongoDB backup; it models the restore semantics at small scale.
- The logical clock is a counter, not wall-clock time, so "point in time"
  means a logical timestamp in the seeded log.
- No real Go agent, Java service, or MongoDB server is involved.
