"""Western Electric run rules over subgroup means.

Rules implemented (numbered as in the Western Electric handbook):
  1. One point beyond 3 sigma from the centre line.
  2. Two of three consecutive points beyond 2 sigma on the same side.
  3. Four of five consecutive points beyond 1 sigma on the same side.
  4. Eight consecutive points on the same side of the centre line.

Each rule returns the list of subgroup indices where the rule fires;
the index reported is the last subgroup of the window that triggers it.
"""


def _z_scores(means, centre, sigma):
    if sigma <= 0:
        raise ValueError("sigma must be positive")
    return [(m - centre) / sigma for m in means]


def rule_one(means, centre, sigma):
    """One point more than 3 sigma from the centre line."""
    return [i for i, z in enumerate(_z_scores(means, centre, sigma))
            if abs(z) > 3]


def rule_two(means, centre, sigma):
    """Two of three consecutive points beyond 2 sigma, same side."""
    z = _z_scores(means, centre, sigma)
    hits = []
    for i in range(len(z) - 2):
        window = z[i:i + 3]
        for side in (1, -1):
            if sum(1 for v in window if side * v > 2) >= 2:
                hits.append(i + 2)
                break
    return hits


def rule_three(means, centre, sigma):
    """Four of five consecutive points beyond 1 sigma, same side."""
    z = _z_scores(means, centre, sigma)
    hits = []
    for i in range(len(z) - 4):
        window = z[i:i + 5]
        for side in (1, -1):
            if sum(1 for v in window if side * v > 1) >= 4:
                hits.append(i + 4)
                break
    return hits


def rule_four(means, centre, sigma):
    """Eight consecutive points on the same side of the centre line."""
    z = _z_scores(means, centre, sigma)
    hits = []
    for i in range(len(z) - 7):
        window = z[i:i + 8]
        if all(v > 0 for v in window) or all(v < 0 for v in window):
            hits.append(i + 7)
    return hits


def apply_rules(means, centre, sigma):
    """Run all four rules; returns {rule_number: [indices]}."""
    return {
        1: rule_one(means, centre, sigma),
        2: rule_two(means, centre, sigma),
        3: rule_three(means, centre, sigma),
        4: rule_four(means, centre, sigma),
    }
