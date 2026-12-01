"""Seeded synthetic consumer credit-card applicant portfolio.

All data is synthetic and generated in code from a fixed seed. No real
borrower, bank, or account data is used anywhere in this project.
"""
import math
import random

# Score bands used across the strategy, experiments, and monitoring.
BANDS = ("Prime", "Near-prime", "Subprime")


def score_band(credit_score):
    """Map a credit score to its risk band."""
    if credit_score >= 720:
        return "Prime"
    if credit_score >= 660:
        return "Near-prime"
    return "Subprime"


def _clip(value, low, high):
    return max(low, min(high, value))


def default_probability(applicant):
    """True (simulated) 12-month default probability for an applicant.

    A logistic function of the application fields. Higher credit score and
    longer history lower the probability; higher DTI, utilisation,
    delinquencies, and inquiries raise it.
    """
    z = (
        -4.0
        - 0.012 * (applicant["credit_score"] - 680)
        + 2.2 * applicant["dti"]
        + 1.0 * applicant["utilization"]
        + 0.35 * applicant["delinquencies"]
        - 0.02 * applicant["history_years"]
        + 0.10 * applicant["inquiries"]
    )
    return 1.0 / (1.0 + math.exp(-z))


def generate_applications(n=5000, seed=42):
    """Generate ``n`` seeded synthetic credit-card applications."""
    rng = random.Random(seed)
    applications = []
    for i in range(n):
        credit_score = int(_clip(rng.gauss(685, 75), 300, 850))
        income = round(math.exp(rng.gauss(11.0, 0.55)), 2)
        dti = round(_clip(rng.gauss(0.28, 0.12), 0.02, 0.65), 4)
        utilization = round(_clip(rng.gauss(0.35, 0.20), 0.0, 0.98), 4)
        history_years = round(max(0.5, rng.gauss(9, 6)), 1)
        delinquencies = rng.choices(
            [0, 1, 2, 3], weights=[0.78, 0.14, 0.06, 0.02]
        )[0]
        inquiries = rng.choices(
            [0, 1, 2, 3, 4, 5, 6], weights=[0.25, 0.25, 0.20, 0.12, 0.08, 0.06, 0.04]
        )[0]
        applicant = {
            "applicant_id": f"APP-{i + 1:05d}",
            "credit_score": credit_score,
            "segment": score_band(credit_score),
            "income": income,
            "dti": dti,
            "utilization": utilization,
            "history_years": history_years,
            "delinquencies": delinquencies,
            "inquiries": inquiries,
        }
        applicant["default_probability"] = round(
            default_probability(applicant), 6
        )
        applicant["defaulted"] = rng.random() < applicant["default_probability"]
        applications.append(applicant)
    return applications
