import pytest
from docstore.balancer import (Chunk, split_chunk, shard_loads,
                               plan_migrations, elasticity_recommendation)


def test_split_oversized_at_median():
    c = Chunk("a", "z", "s1", [f"k{i:02d}" for i in range(10)])
    parts = split_chunk(c, 6)
    assert len(parts) == 2
    assert parts[0].high == parts[1].low == "k05"
    assert sum(p.size for p in parts) == 10


def test_no_split_when_small_and_bad_max():
    assert len(split_chunk(Chunk("a", "z", "s1", ["k1"]), 6)) == 1
    with pytest.raises(ValueError):
        split_chunk(Chunk("a", "z", "s1", []), 1)


def test_balancer_reduces_imbalance():
    chunks = [Chunk(f"{i}", f"{i+1}", "s1", [f"k{i}"] * 10) for i in range(4)]
    moves = plan_migrations(chunks, ["s1", "s2"], threshold=1)
    loads = shard_loads(chunks)
    assert moves and abs(loads["s1"] - loads["s2"]) <= 1


def test_balancer_throttle_max_moves():
    chunks = [Chunk(f"{i}", f"{i+1}", "s1", [f"k{i}"] * 10) for i in range(6)]
    assert len(plan_migrations(chunks, ["s1", "s2"], max_moves=1)) == 1


def test_balancer_no_move_when_balanced():
    chunks = [Chunk("a", "m", "s1", ["k"] * 5), Chunk("m", "z", "s2", ["k"] * 5)]
    assert plan_migrations(chunks, ["s1", "s2"]) == []


def test_elasticity_scale_out():
    chunks = [Chunk("a", "z", "s1", ["k"] * 250)]
    rec = elasticity_recommendation(chunks, ["s1", "s2"], 100)
    assert rec["scale_out"] and rec["shards_needed"] == 3
    rec2 = elasticity_recommendation(chunks[:1], ["s1", "s2", "s3"], 100)
    assert not rec2["scale_out"]
