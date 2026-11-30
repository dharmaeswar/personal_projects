"""Collections Infra perf demo: seed a Notion-style database, then load it.

A "workspace" tenant defines a database collection with the same shape as
a Notion database: rows with a title, a status, and a numeric property.
The demo seeds 2,000 rows through the batched write path, then runs mixed
read/write load across 8 workers and prints P50/P95 latency, throughput,
and write-path stats. All numbers are local-model numbers from this
in-memory platform, not production benchmarks.
"""

from query_platform import FieldDef, QueryPlatformService
from query_platform.perf import LoadHarness
from query_platform.writes import WritePath


def main():
    svc = QueryPlatformService()
    svc.define_schema("workspace", "projects", [
        FieldDef("title", "string", required=True),
        FieldDef("status", "string", required=True),
        FieldDef("amount", "number", required=True),
        FieldDef("owner", "string"),
    ])

    path = WritePath(svc, max_pending=500)
    seeded_total = {"applied": 0, "duplicates": 0, "conflicts": 0}
    for i in range(2000):
        path.submit("workspace", "projects", f"row-{i}", {
            "title": f"project row {i}",
            "status": "open" if i % 4 else "done",
            "amount": (i * 37) % 5000,
            "owner": "team-a" if i % 2 else "team-b",
        })
        if path.pending >= 500:
            flushed = path.flush()
            for k in seeded_total:
                seeded_total[k] += flushed[k]
    flushed = path.flush()
    for k in seeded_total:
        seeded_total[k] += flushed[k]
    print(f"seeded: {seeded_total} (rows in store: {svc.store.count('workspace', 'projects')})")

    harness = LoadHarness(svc)
    report = harness.run("workspace", "projects", workers=8, ops_per_worker=100)
    print("\n-- load report (local model, in-memory) --")
    print(f"operations: {report['operations']} in {report['elapsed_s']}s "
          f"({report['throughput_ops_per_s']} ops/s), errors: {report['errors']}")
    for op, stats in report["latency"].items():
        print(f"{op}: count={stats['count']} p50={stats['p50_ms']:.3f}ms "
              f"p95={stats['p95_ms']:.3f}ms max={stats['max_ms']:.3f}ms")
    print("\n-- sample query: open rows, top amounts --")
    print(svc.query("workspace", "projects", {
        "filter": {"status": "open"}, "sort": [("amount", "desc")],
        "limit": 3, "aggregate": {"count": True}}))


if __name__ == "__main__":
    main()
