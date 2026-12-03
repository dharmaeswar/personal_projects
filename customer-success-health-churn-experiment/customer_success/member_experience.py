"""Member digital-experience experiment (added Dec 3, 2026, for the Oscar
Health Senior Data Scientist, Oswell role).

A health-plan member's first weeks: how fast they reach a first key action
in the app (view ID card, check a claim, find care), how much they use the
digital tools in the first 30 days, and how they rate the experience.
The treatment is a guided digital onboarding plus an AI-assistant experience
inside the member app; the control is the standard app.

All members, outcomes and effects are synthetic (fixed seed). The generator
plants effects of known size so every estimate can be checked against the
truth: treatment cuts time-to-first-action by 4 days, lifts 30-day sessions
by 1.5, and lifts the experience score by 4 points. Nothing here describes
real members, real health-plan data or a real deployment.
"""
import random

PLANS = ("Individual", "Family", "Small Group")


def generate_members(n=2000, seed=20261203):
    """Return a list of member dicts with a randomized digital-experience arm."""
    rng = random.Random(seed)
    members = []
    for i in range(n):
        plan = rng.choices(PLANS, weights=[0.5, 0.35, 0.15])[0]
        months = rng.randint(1, 24)
        latent = rng.betavariate(2.5, 2.0)  # underlying digital engagement, 0..1
        treat = rng.random() < 0.5
        # Pre-period app sessions (last 30 days before enrolment in the test):
        # the CUPED covariate — strongly predicts post-period sessions.
        pre_sessions = max(0, round(rng.gauss(4 + 18 * latent, 4)))
        # Days to first key action in the app (planted -4 days for treatment).
        time_to_first_action = max(
            1, round(rng.gauss(12 - 8 * latent, 4) - (4 if treat else 0))
        )
        # Sessions in the first 30 days (planted +1.5 for treatment).
        sessions_30d = max(
            0, round(rng.gauss(6 + 14 * latent, 4) + (1.5 if treat else 0))
        )
        # Member-experience score 0-100 (planted +4 points for treatment).
        experience = max(
            0, min(100, round(rng.gauss(55 + 30 * latent, 10) + (4 if treat else 0)))
        )
        members.append(
            {
                "member_id": i,
                "plan": plan,
                "months_enrolled": months,
                "treat": treat,
                "pre_sessions": pre_sessions,
                "time_to_first_action_days": time_to_first_action,
                "sessions_30d": sessions_30d,
                "experience_score": experience,
            }
        )
    return members


def evaluate_member_experiment(members):
    """Full read-out of the member digital-experience A/B test.

    Primary metric: time-to-first-action (days). Secondary: 30-day sessions
    (raw and CUPED-adjusted on pre-period sessions) and experience score.
    Returns the SRM check, Welch t-tests, the CUPED theta, and a SHIP/HOLD
    call: SHIP only when the primary metric is significant and the split
    shows no sample-ratio mismatch.
    """
    from customer_success import experiments

    treat = [m for m in members if m["treat"]]
    control = [m for m in members if not m["treat"]]
    srm = experiments.srm_chi2(len(treat), len(control))
    tfa = experiments.welch_ttest(
        [m["time_to_first_action_days"] for m in treat],
        [m["time_to_first_action_days"] for m in control],
    )
    sessions = experiments.welch_ttest(
        [m["sessions_30d"] for m in treat],
        [m["sessions_30d"] for m in control],
    )
    theta = experiments.cuped_theta(
        [m["sessions_30d"] for m in members],
        [m["pre_sessions"] for m in members],
    )
    adj_t, _ = experiments.cuped_adjust(
        [m["sessions_30d"] for m in treat],
        [m["pre_sessions"] for m in treat],
        theta=theta,
    )
    adj_c, _ = experiments.cuped_adjust(
        [m["sessions_30d"] for m in control],
        [m["pre_sessions"] for m in control],
        theta=theta,
    )
    sessions_cuped = experiments.welch_ttest(adj_t, adj_c)
    experience = experiments.welch_ttest(
        [m["experience_score"] for m in treat],
        [m["experience_score"] for m in control],
    )
    ship = tfa["p"] < 0.05 and tfa["diff"] < 0 and srm["p"] > 0.05
    return {
        "n_treat": len(treat),
        "n_control": len(control),
        "srm": srm,
        "time_to_first_action": tfa,
        "sessions_30d": sessions,
        "cuped_theta": round(theta, 3),
        "sessions_30d_cuped": sessions_cuped,
        "experience_score": experience,
        "recommendation": "SHIP" if ship else "HOLD",
    }
