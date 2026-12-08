"""Business impact with selection-bias control.

Estimates how assistant use relates to support contacts and connectivity
subscription conversion. Users self-select into the assistant, so a naive
treated-vs-untreated comparison is biased: heavy support users adopt first.
Propensity stratification (by prior support contacts and tenure) compares
like with like inside each stratum, then weights the strata — the credible
estimate leadership should see, next to the naive one for contrast.
"""

import random


def build_user_panel(n_users=240, seed=11):
    """Seeded user panel: half assistant users, half not, with covariates.

    Planted truth: the assistant cuts support contacts by 0.8/month and
    lifts subscription conversion by 6 points. Adoption is skewed toward
    heavy prior support users, which biases the naive comparison.
    """
    rng = random.Random(seed)
    users = []
    for i in range(n_users):
        tenure = rng.choice([3, 12, 24, 36])
        prior_contacts = rng.choice([0, 1, 2, 4])
        # Heavier prior users adopt the assistant more often.
        adopt_p = 0.25 + 0.15 * prior_contacts
        treated = rng.random() < adopt_p
        base_contacts = 0.4 + 0.35 * prior_contacts + (0.2 if tenure < 12 else 0.0)
        contacts = max(0.0, base_contacts - (0.8 if treated else 0.0) + rng.uniform(-0.2, 0.2))
        base_conv = 0.18 + (0.05 if tenure >= 24 else 0.0)
        converted = rng.random() < base_conv + (0.06 if treated else 0.0)
        users.append({
            "user_id": f"u-{i + 1:03d}",
            "treated": treated,
            "tenure_months": tenure,
            "prior_contacts": prior_contacts,
            "support_contacts": round(contacts, 2),
            "converted": converted,
        })
    return users


def _stratum(user):
    prior_band = "low" if user["prior_contacts"] <= 1 else "high"
    tenure_band = "new" if user["tenure_months"] < 12 else "established"
    return f"{prior_band}-{tenure_band}"


def impact_estimate(users):
    """Naive vs propensity-stratified estimates of the assistant's effect."""
    treated = [u for u in users if u["treated"]]
    control = [u for u in users if not u["treated"]]
    if not treated or not control:
        return {}

    def mean(rows, key):
        return sum(r[key] for r in rows) / len(rows)

    naive = {
        "contacts_diff": round(mean(treated, "support_contacts") - mean(control, "support_contacts"), 3),
        "conversion_diff": round(mean(treated, "converted") - mean(control, "converted"), 3),
    }

    strata = {}
    for u in users:
        strata.setdefault(_stratum(u), {"treated": [], "control": []})
        strata[_stratum(u)]["treated" if u["treated"] else "control"].append(u)
    weighted_contacts = weighted_conv = total_weight = 0.0
    for rows in strata.values():
        if not rows["treated"] or not rows["control"]:
            continue
        weight = len(rows["treated"]) + len(rows["control"])
        weighted_contacts += weight * (mean(rows["treated"], "support_contacts")
                                       - mean(rows["control"], "support_contacts"))
        weighted_conv += weight * (mean(rows["treated"], "converted")
                                   - mean(rows["control"], "converted"))
        total_weight += weight
    stratified = {
        "contacts_diff": round(weighted_contacts / total_weight, 3) if total_weight else 0.0,
        "conversion_diff": round(weighted_conv / total_weight, 3) if total_weight else 0.0,
    }
    return {
        "n_treated": len(treated),
        "n_control": len(control),
        "naive": naive,
        "stratified": stratified,
        "planted_contacts_effect": -0.8,
        "planted_conversion_effect": 0.06,
    }
