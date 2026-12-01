"""Root-cause and deep-dive analysis: where is member friction coming from?

Finds the intents, products and channels behind repeat contacts and
unresolved contacts, and ranks them by a friction score so an Operations
team can prioritise fixes.
"""


def repeat_contact_drivers(contacts, top_n=5):
    """Intents behind repeat contacts: (intent, repeaters, share)."""
    by_member = {}
    for c in contacts:
        by_member.setdefault(c["member_id"], []).append(c)
    repeaters = {m for m, cs in by_member.items() if len(cs) > 1}
    counts = {}
    for m in repeaters:
        for c in by_member[m]:
            counts[c["intent"]] = counts.get(c["intent"], 0) + 1
    total = sum(counts.values()) or 1
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    return [(intent, n, n / total) for intent, n in ranked[:top_n]]


def friction_pareto(contacts):
    """Unresolved contacts by intent, ranked with cumulative share.

    Returns a list of (intent, n_unresolved, share, cumulative_share).
    """
    unresolved = [c for c in contacts if not c["resolved"]]
    counts = {}
    for c in unresolved:
        counts[c["intent"]] = counts.get(c["intent"], 0) + 1
    total = len(unresolved) or 1
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    out, cum = [], 0.0
    for intent, n in ranked:
        share = n / total
        cum += share
        out.append((intent, n, share, cum))
    return out


def driver_table(contacts):
    """Per-intent friction table: volume, repeat rate, unresolved rate.

    Friction score = share of all contacts x unresolved rate, so the
    ranking reflects both how common an intent is and how often it fails.
    """
    groups = {}
    for c in contacts:
        groups.setdefault(c["intent"], []).append(c)
    by_member_intent = {}
    for c in contacts:
        key = (c["member_id"], c["intent"])
        by_member_intent[key] = by_member_intent.get(key, 0) + 1
    n_all = len(contacts) or 1
    table = {}
    for intent in sorted(groups):
        cs = groups[intent]
        members = {c["member_id"] for c in cs}
        repeaters = sum(1 for m in members
                        if by_member_intent.get((m, intent), 0) > 1)
        unresolved = sum(1 for c in cs if not c["resolved"])
        table[intent] = {
            "n": len(cs),
            "volume_share": len(cs) / n_all,
            "repeat_member_rate": repeaters / len(members) if members else None,
            "unresolved_rate": unresolved / len(cs),
            "friction_score": (len(cs) / n_all) * (unresolved / len(cs)),
        }
    return table
