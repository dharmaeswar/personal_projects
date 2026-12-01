"""Coordinated-activity clustering (graph-based approach).

Bots rarely act alone: a fake-account wave or a scraping ring shares
infrastructure. Two accounts are linked only when they share BOTH an
IP subnet AND an identical user-agent string AND were created close
together in time. Requiring the pair of signals matters: a shared
user-agent alone is too coarse (one popular client links the whole
population into a single component through transitive chaining), and
a shared subnet alone is too weak (carrier-grade NAT puts strangers
behind one address). The pair plus creation proximity is the
coordinated-activity signal. Connected components (union-find) over
those links are the candidate coordinated clusters. A cluster is
flagged when it is large enough to matter and its members look
bot-like on average.

This is a deliberately small graph step: shared signals plus creation
proximity, no learned embeddings, fully explainable per cluster.
"""

CREATION_WINDOW_DAYS = 7
MIN_CLUSTER_SIZE = 3


class UnionFind:
    def __init__(self, items):
        self.parent = {item: item for item in items}

    def find(self, item):
        parent = self.parent[item]
        if parent != item:
            self.parent[item] = self.find(parent)
        return self.parent[item]

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def find_clusters(signals, creation_window_days=CREATION_WINDOW_DAYS):
    """Group accounts into clusters sharing infrastructure signals.

    `signals` is a list of identity-signal dicts (see features.py).
    Returns a list of clusters; each cluster is a sorted list of
    account ids with at least 2 members.
    """
    ids = [s["account_id"] for s in signals]
    uf = UnionFind(ids)
    by_pair = {}
    for s in signals:
        if s.get("ip_subnet") and s.get("user_agent"):
            by_pair.setdefault((s["ip_subnet"], s["user_agent"]), []).append(s)
    for group in by_pair.values():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if abs(a["created_day"] - b["created_day"]) <= creation_window_days:
                    uf.union(a["account_id"], b["account_id"])
    clusters = {}
    for account_id in ids:
        clusters.setdefault(uf.find(account_id), []).append(account_id)
    return [sorted(members) for members in clusters.values() if len(members) >= 2]


def flag_clusters(clusters, anomaly_scores, min_size=MIN_CLUSTER_SIZE,
                  min_mean_score=2.0):
    """Flag clusters that are both large and bot-like on average.

    `anomaly_scores` maps account_id -> combined anomaly score.
    Returns a list of dicts with the cluster, its size and its mean
    anomaly score, most suspicious first.
    """
    flagged = []
    for members in clusters:
        if len(members) < min_size:
            continue
        scores = [anomaly_scores.get(m, 0.0) for m in members]
        mean_score = sum(scores) / len(scores)
        if mean_score >= min_mean_score:
            flagged.append({
                "members": members,
                "size": len(members),
                "mean_anomaly_score": round(mean_score, 3),
            })
    return sorted(flagged, key=lambda c: c["mean_anomaly_score"], reverse=True)
