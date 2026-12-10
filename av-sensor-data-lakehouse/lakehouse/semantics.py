"""Semantic enrichment and edge-case mining for AV driving data.

Models the AV Labs Platform idea in plain Python: turn raw multimodal
recordings into searchable semantic tags, mine rare long-tail edge cases,
and score an evaluation dataset for coverage. All inputs are synthetic
scene descriptors; no real driving data, perception model, or Uber
system is claimed.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass

RARE_TAGS = {"unprotected_left", "occluded_pedestrian", "construction_zone",
             "emergency_vehicle", "jaywalker", "debris_in_lane"}

@dataclass(frozen=True)
class Scene:
    scene_id: str
    tags: tuple
    ego_speed_mps: float
    min_ttc_s: float  # time-to-collision, seconds
    sensor_dropout: bool = False

def semantic_tags(scene):
    """Derive searchable tags from a scene descriptor."""
    tags=set(scene.tags)
    if scene.min_ttc_s < 2.0: tags.add("near_miss")
    if scene.ego_speed_mps == 0: tags.add("ego_stopped")
    if scene.sensor_dropout: tags.add("sensor_dropout")
    return frozenset(tags)

def rarity_score(scene, corpus_counts, total):
    """Higher = rarer tags; rare-tag bonus for long-tail mining."""
    tags=semantic_tags(scene)
    if not tags or total==0: return 0.0
    score=sum(1.0-(corpus_counts.get(t,0)/total) for t in tags)/len(tags)
    score+=0.25*len(tags & RARE_TAGS)
    if "near_miss" in tags: score+=0.2
    return round(score,6)

def mine_edge_cases(scenes, top_k=10):
    """Return top-k scenes by rarity, deterministic tie-break by id."""
    counts=Counter()
    for s in scenes: counts.update(semantic_tags(s))
    ranked=sorted(scenes, key=lambda s:(-rarity_score(s,counts,len(scenes)), s.scene_id))
    return [(s.scene_id, rarity_score(s,counts,len(scenes)), sorted(semantic_tags(s))) for s in ranked[:top_k]]

def dataset_coverage(scenes, required_tags):
    """Fraction of required semantic tags present; lists missing tags."""
    present=set()
    for s in scenes: present.update(semantic_tags(s))
    req=set(required_tags)
    covered=sorted(req & present); missing=sorted(req-present)
    return {"coverage": round(len(covered)/len(req),6) if req else 1.0,
            "covered": covered, "missing": missing, "scene_count": len(scenes)}

def select_eval_set(scenes, required_tags, max_scenes=50):
    """Greedy set-cover: pick scenes covering most uncovered required tags,
    preferring rarer scenes on ties. Objective metric for dataset quality."""
    counts=Counter()
    for s in scenes: counts.update(semantic_tags(s))
    uncovered=set(required_tags); chosen=[]; pool=list(scenes)
    while uncovered and pool and len(chosen)<max_scenes:
        def key(s):
            gain=len(semantic_tags(s)&uncovered)
            return (-gain, -rarity_score(s,counts,len(scenes)), s.scene_id)
        best=min(pool, key=key)
        if not (semantic_tags(best)&uncovered): break
        chosen.append(best); uncovered-=semantic_tags(best); pool.remove(best)
    return chosen
