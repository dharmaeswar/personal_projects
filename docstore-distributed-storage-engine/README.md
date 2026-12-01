# Docstore Distributed Storage Engine

A sharded, replicated document-store engine in the shape of Uber's
Distributed Storage team (Docstore & TiDB): a consistent-hash ring
places each document on three replica nodes, quorum writes and reads
keep it available through node failures, storage tiering and WAL
compaction keep the footprint efficient, and a self-service
provisioning layer lets developers create collections, scale the
cluster, and read capacity reports without a ticket.

Built as the role project for **Uber — Senior Software Engineer,
Distributed Storage (Docstore & TiDB), Job 304777, Sunnyvale CA**.
All data is seeded and synthetic. The code is Python (standard library
only); production Docstore/TiDB are Go/C++ systems, so this project
demonstrates the storage semantics — sharding, replication, quorum,
tiering, compaction, re-replication — not the production languages or
Uber internals.

## What it does

- **Sharding** — a consistent-hash ring with virtual nodes maps each
  key to a replica set; adding or removing a node moves only the keys
  whose neighbourhood changes, then rebalances them.
- **Replication & quorum** — replication factor 3, quorum 2. Writes
  need a quorum of replica acks; reads need a quorum of answers, pick
  the highest version, and read-repair stale replicas.
- **Resiliency** — a node failure keeps every key readable while a
  quorum of its replicas stays up. Health checks list
  under-replicated keys; re-replication restores the target factor
  after recovery, including keys written during the outage.
- **Storage efficiency** — hot/cold tiering migrates documents
  untouched for N logical ticks to the cold tier; compaction folds
  each node's write-ahead log into its snapshot and truncates it.
- **Self-service provisioning** — create collections, scale out /
  scale back with automatic rebalance, and print a per-node capacity
  report (docs, hot/cold split, bytes, WAL depth).

## Layout

- `docstore/hashing.py` — consistent-hash ring, virtual nodes, replica sets
- `docstore/node.py` — one storage node: versioned store, WAL, snapshot, compaction
- `docstore/cluster.py` — the cluster: quorum reads/writes, membership, rebalance, re-replication
- `docstore/tiering.py` — hot/cold tiering and WAL compaction
- `docstore/resilience.py` — health checks, failover report, re-replication driver
- `docstore/provisioning.py` — collections, scale-out/back, capacity reports
- `docstore/cli.py` — `demo` command: full end-to-end storage story
- `tests/` — pytest suite (38 tests)

## How to run

```bash
python -m docstore.cli demo            # 200 docs, 5 nodes, 3 zones
python -m docstore.cli demo --docs 30 --nodes 5
python -m pytest tests/ -q             # 38 tests
```

Example demo output (30 docs):

```text
cluster: 5 nodes, RF=3, quorum=2
wrote 30 documents to collection 'rides'
node-1 failed (simulated zone outage)
keys still readable under quorum: 30/30
under-replicated keys after failure: 19
node-1 recovered; re-replicated 0 keys
under-replicated keys after repair: 0
tiering: moved 63 documents to cold tier (hot=27, cold=63); compacted 90 WAL entries
scaled out: added node-5, moved 20 keys
capacity: 6/6 nodes live, 90 stored docs, 2940 bytes
```

## Design notes

- Versions are per-key and monotonic; a write that reaches at least
  one replica records its version even if it misses quorum, so the
  next write never reuses a version that is already stored.
- Deletes are versioned tombstones (a write of `None`), so a delete
  wins over older values on every replica.
- Rebalance never deletes the only surviving copy: stale copies are
  cleaned up only once a live desired replica holds the latest
  version.
- The logical clock advances on every read/write and drives tiering;
  there is no wall-clock dependence, so tests are deterministic.
