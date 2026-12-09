"""Demo: sharding and partitioning for the model API gateway.

Builds a 4-shard ring over 4,000 synthetic API keys, shows the key
distribution, adds a 5th shard and reports how few keys moved, removes
a shard and reports the same, then fans out 200 key lookups across
shards with one slow shard timing out inside the batch deadline.
"""

import time

from gateway.sharding import ConsistentHashRing, ShardRouter, fan_out


def main():
    keys = [f"api-key-{i:05d}" for i in range(4000)]
    ring = ConsistentHashRing(["shard-a", "shard-b", "shard-c", "shard-d"])
    print("4 shards, 4000 keys:", ring.distribution(keys))

    before = {key: ring.shard_for(key) for key in keys}
    ring.add_shard("shard-e")
    moved = ring.moved_keys(keys, before)
    print(f"Added shard-e: {len(moved)} of {len(keys)} keys moved "
          f"({100 * len(moved) / len(keys):.1f}%), all to shard-e")

    before = {key: ring.shard_for(key) for key in keys}
    ring.remove_shard("shard-b")
    moved = ring.moved_keys(keys, before)
    print(f"Removed shard-b: {len(moved)} of {len(keys)} keys moved "
          f"({100 * len(moved) / len(keys):.1f}%)")

    router = ShardRouter(ring)
    for key in keys:
        router.route(key)
    print("Hot shards (>=900 routed requests):", router.hot_shards(900))

    def lookup(key):
        if key == "api-key-00199":
            time.sleep(10)  # one slow key
        return ring.shard_for(key)

    started = time.monotonic()
    report = fan_out(keys[:200], lookup, timeout_s=1.0, max_workers=8)
    print(f"Fan-out of 200 lookups: {len(report['results'])} done, "
          f"{len(report['timed_out'])} timed out, "
          f"{len(report['errors'])} errors, in {time.monotonic() - started:.2f}s")


if __name__ == "__main__":
    main()
