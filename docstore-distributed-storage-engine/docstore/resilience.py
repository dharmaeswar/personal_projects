"""Defensive resiliency: health checks, failover reporting, repair.

A cluster stays readable while a quorum of each key's replicas is up.
These helpers answer the two on-call questions — "what is
under-replicated?" and "can we still serve reads?" — and drive the
re-replication that restores the target factor after a failure.
"""


def check_health(cluster):
    """Per-key health: (key, live replicas, desired replicas) for the sick.

    Returns a list of under-replicated keys only; an empty list means
    the cluster is fully replicated.
    """
    sick = []
    for key in cluster.all_keys():
        live = cluster.live_replica_count(key)
        if live < cluster.replication_factor:
            sick.append((key, live, cluster.replication_factor))
    return sick


def failover_report(cluster):
    """Per-key readability: True when a quorum of replicas is live."""
    report = {}
    for key in cluster.all_keys():
        live = sum(
            1
            for node_id in cluster.replica_set(key)
            if cluster.nodes[node_id].up
        )
        report[key] = live >= cluster.quorum
    return report


def re_replicate(cluster) -> int:
    """Restore target replication; returns the number of keys repaired."""
    return cluster.re_replicate()
