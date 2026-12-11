"""Analytics & behavior-change evaluation on a synthetic member panel.

Added Dec 11, 2026 for the CVS Health Data Scientist, Analytics &
Behavior Change posting (R1126578): turn member data into a measured
behavior-change recommendation -- who is unlikely to complete a healthy
action (medication refill adherence / preventive screening), whether a
randomized reminder nudge actually moves completion, for whom it works,
and whether a guardrail (message opt-out) stays clean.

Honest note: every member is synthetic and seeded. The nudge effect is
planted with a known size so each estimate can be checked against the
truth. No real CVS, pharmacy, patient or member data is used, and this
is not a claim of healthcare employment. Standard library only.
"""
import math
import random

# Planted truth the estimators must recover.
PLANTED_NUDGE_LIFT = 0.06          # +6 points completion, treated vs control
PLANTED_OPTOUT_LIFT = 0.0          # guardrail: nudge must not raise opt-outs


def _norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def generate_members(n=6000, seed=1126579):
    """Seeded synthetic members with a randomized reminder-nudge arm.

    Baseline completion rises with prior adherence and digital engagement
    and falls with chronic-condition count and distance to pharmacy.
    Treated members get the planted lift, larger for low-engagement
    members (the segment a behavior-change team would target first).
    """
    rng = random.Random(seed)
    members = []
    for i in range(n):
        age = rng.randint(22, 84)
        chronic = min(5, max(0, round(rng.gauss(1.4, 1.2))))
        prior_adherence = min(1.0, max(0.0, rng.gauss(0.62, 0.22)))
        engagement = min(1.0, max(0.0, rng.gauss(0.5, 0.25)))  # app/portal use
        distance_mi = round(abs(rng.gauss(4.0, 3.0)), 1)
        treated = 1 if rng.random() < 0.5 else 0
        p = (0.18 + 0.45 * prior_adherence + 0.20 * engagement
             - 0.04 * chronic - 0.008 * distance_mi)
        if treated:
            p += PLANTED_NUDGE_LIFT + (0.04 if engagement < 0.4 else 0.0)
        p = min(0.97, max(0.02, p))
        completed = 1 if rng.random() < p else 0
        p_optout = 0.012 + PLANTED_OPTOUT_LIFT * treated
        opted_out = 1 if rng.random() < p_optout else 0
        members.append({
            "member_id": i, "age": age, "chronic_conditions": chronic,
            "prior_adherence": round(prior_adherence, 3),
            "digital_engagement": round(engagement, 3),
            "distance_mi": distance_mi, "treated": treated,
            "completed": completed, "opted_out": opted_out,
        })
    return members


def two_proportion_test(treat_hits, treat_n, control_hits, control_n):
    """Two-proportion z-test with 95% CI on the difference."""
    p1, p0 = treat_hits / treat_n, control_hits / control_n
    diff = p1 - p0
    se = math.sqrt(p1 * (1 - p1) / treat_n + p0 * (1 - p0) / control_n)
    z = diff / se if se else 0.0
    return {
        "treat_rate": round(p1, 4), "control_rate": round(p0, 4),
        "diff": round(diff, 4), "z": round(z, 2),
        "p": round(2 * (1 - _norm_cdf(abs(z))), 4),
        "ci95": (round(diff - 1.96 * se, 4), round(diff + 1.96 * se, 4)),
    }


def srm_check(members, expected_frac=0.5):
    """Sample-ratio-mismatch chi-square on the randomized split."""
    n_t = sum(m["treated"] for m in members)
    n = len(members)
    e_t, e_c = n * expected_frac, n * (1 - expected_frac)
    chi2 = (n_t - e_t) ** 2 / e_t + (n - n_t - e_c) ** 2 / e_c
    return {"n_treat": n_t, "n_control": n - n_t,
            "chi2": round(chi2, 2),
            "p": round(max(0.0, 2 * (1 - _norm_cdf(math.sqrt(chi2)))), 4)}


def segment_lifts(members):
    """Nudge lift by engagement band and chronic-condition band."""
    def lift(rows):
        t = [m for m in rows if m["treated"]]
        c = [m for m in rows if not m["treated"]]
        if not t or not c:
            return None
        return two_proportion_test(sum(m["completed"] for m in t), len(t),
                                   sum(m["completed"] for m in c), len(c))
    return {
        "low_engagement": lift([m for m in members
                                if m["digital_engagement"] < 0.4]),
        "high_engagement": lift([m for m in members
                                 if m["digital_engagement"] >= 0.4]),
        "chronic_2plus": lift([m for m in members
                               if m["chronic_conditions"] >= 2]),
        "chronic_under2": lift([m for m in members
                                if m["chronic_conditions"] < 2]),
    }


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


def completion_propensity(members, seed=7, epochs=300, lr=0.5):
    """Logistic regression from scratch: who completes without a nudge?

    Trained on control members only (no treatment leakage), judged by
    AUC on held-out control members. Features: prior adherence, digital
    engagement, chronic count, distance, age.
    """
    feats = ["prior_adherence", "digital_engagement", "chronic_conditions",
             "distance_mi", "age"]
    control = [m for m in members if not m["treated"]]
    rng = random.Random(seed)
    rng.shuffle(control)
    cut = int(0.7 * len(control))
    train, test = control[:cut], control[cut:]
    means = {f: sum(m[f] for m in train) / len(train) for f in feats}
    sds = {f: (math.sqrt(sum((m[f] - means[f]) ** 2 for m in train)
                          / len(train)) or 1.0) for f in feats}

    def vec(m):
        return [(m[f] - means[f]) / sds[f] for f in feats]

    w, b = [0.0] * len(feats), 0.0
    for _ in range(epochs):
        gw, gb = [0.0] * len(feats), 0.0
        for m in train:
            x, y = vec(m), m["completed"]
            err = _sigmoid(b + sum(wi * xi for wi, xi in zip(w, x))) - y
            for j in range(len(feats)):
                gw[j] += err * x[j]
            gb += err
        for j in range(len(feats)):
            w[j] -= lr * (gw[j] / len(train) + 0.01 * w[j])
        b -= lr * gb / len(train)
    scored = sorted(((_sigmoid(b + sum(wi * xi for wi, xi in zip(w, vec(m)))),
                      m["completed"]) for m in test), key=lambda s: -s[0])
    pos = sum(y for _, y in scored)
    neg = len(scored) - pos
    rank_sum = sum(len(scored) - i for i, (_, y) in enumerate(scored) if y)
    auc = (rank_sum - pos * (pos + 1) / 2) / (pos * neg) if pos and neg else 0.0
    # Targeting read: completion rate in the lowest-propensity quintile.
    quintile = scored[int(0.8 * len(scored)):]
    return {
        "auc_held_out": round(auc, 3),
        "weights": {f: round(wi, 3) for f, wi in zip(feats, w)},
        "lowest_quintile_completion": round(
            sum(y for _, y in quintile) / len(quintile), 4),
        "overall_control_completion": round(
            sum(m["completed"] for m in control) / len(control), 4),
    }


def behavior_change_report(members=None):
    """One-call stakeholder readout: effect, segments, guardrail, targeting."""
    members = members if members is not None else generate_members()
    treat = [m for m in members if m["treated"]]
    control = [m for m in members if not m["treated"]]
    effect = two_proportion_test(sum(m["completed"] for m in treat), len(treat),
                                 sum(m["completed"] for m in control),
                                 len(control))
    guardrail = two_proportion_test(sum(m["opted_out"] for m in treat),
                                    len(treat),
                                    sum(m["opted_out"] for m in control),
                                    len(control))
    segments = segment_lifts(members)
    ship = (effect["p"] < 0.05 and effect["diff"] > 0
            and guardrail["p"] >= 0.05)
    return {
        "n_members": len(members),
        "srm": srm_check(members),
        "completion_effect": effect,
        "optout_guardrail": guardrail,
        "segments": segments,
        "propensity": completion_propensity(members),
        "recommendation": ("SHIP the reminder nudge, low-engagement members "
                           "first" if ship else "HOLD -- effect or guardrail "
                           "does not clear the bar"),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(behavior_change_report(), indent=2))
