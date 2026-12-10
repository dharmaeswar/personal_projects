"""Champion/challenger promotion gate.

Independent validation ends in a decision, not just metrics. This gate
takes the champion's and challenger's validation evidence and returns
PROMOTE, HOLD, or REJECT with the reasons spelled out, so the decision
can be handed to an examiner as-is.

Hard stops (REJECT): the challenger breaches the four-fifths
disparate-impact floor, or it is materially worse than the champion on
discrimination. Soft stops (HOLD): marginal discrimination, a wide
equal-opportunity gap, population drift, or poor calibration — fixable
with more evidence, a threshold change, or a monitoring plan.
"""

from dataclasses import dataclass, field

DI_FLOOR = 0.80            # four-fifths rule
AUC_MATERIAL_LOSS = -0.02  # challenger this much worse: reject
AUC_MARGINAL_LOSS = -0.005  # challenger slightly worse: hold
EQUAL_OPP_GAP_MAX = 0.10
PSI_MAX = 0.25
CALIBRATION_ERR_MAX = 0.05


@dataclass
class GateDecision:
    decision: str  # PROMOTE | HOLD | REJECT
    reasons: list = field(default_factory=list)

    def render(self):
        lines = [f"Promotion gate: {self.decision}"]
        lines += [f"  - {r}" for r in self.reasons]
        return "\n".join(lines)


def promotion_gate(champion_auc, challenger_auc, di_ratio,
                   equal_opportunity_gap=None, psi=None,
                   calibration_error=None):
    """Decide whether the challenger may replace the champion.

    champion_auc / challenger_auc: ROC-AUC on the same test set.
    di_ratio: challenger disparate-impact ratio (min/max flag rate).
    Optional evidence, when supplied, is gated too; missing evidence
    is itself a HOLD, never a silent pass.
    """
    reasons = []
    decision = "PROMOTE"

    def hold(reason):
        nonlocal decision
        if decision == "PROMOTE":
            decision = "HOLD"
        reasons.append(reason)

    def reject(reason):
        nonlocal decision
        decision = "REJECT"
        reasons.append(reason)

    auc_delta = challenger_auc - champion_auc
    if auc_delta <= AUC_MATERIAL_LOSS:
        reject(f"Challenger AUC {challenger_auc:.3f} is materially below "
               f"champion {champion_auc:.3f} (delta {auc_delta:+.3f}).")
    elif auc_delta < AUC_MARGINAL_LOSS:
        hold(f"Challenger AUC {challenger_auc:.3f} trails champion "
             f"{champion_auc:.3f} (delta {auc_delta:+.3f}); "
             "promotion needs a documented offsetting benefit.")
    else:
        reasons.append(f"Discrimination holds: challenger AUC "
                       f"{challenger_auc:.3f} vs champion "
                       f"{champion_auc:.3f} (delta {auc_delta:+.3f}).")

    if di_ratio < DI_FLOOR:
        reject(f"Disparate-impact ratio {di_ratio:.2f} breaches the "
               f"four-fifths floor ({DI_FLOOR:.2f}); fair-lending review "
               "required before any promotion.")
    else:
        reasons.append(f"Disparate-impact ratio {di_ratio:.2f} clears "
                       f"the four-fifths floor ({DI_FLOOR:.2f}).")

    if equal_opportunity_gap is None:
        hold("Equal-opportunity gap not evidenced; supply group capture "
             "rates before promotion.")
    elif equal_opportunity_gap > EQUAL_OPP_GAP_MAX:
        hold(f"Equal-opportunity gap {equal_opportunity_gap:.2f} exceeds "
             f"{EQUAL_OPP_GAP_MAX:.2f}; investigate group capture rates.")
    else:
        reasons.append(f"Equal-opportunity gap "
                       f"{equal_opportunity_gap:.2f} within tolerance.")

    if psi is None:
        hold("Population stability (PSI) not evidenced; supply drift "
             "evidence before promotion.")
    elif psi >= PSI_MAX:
        hold(f"PSI {psi:.2f} signals major population shift "
             f"(>= {PSI_MAX:.2f}); revalidate on current population.")
    else:
        reasons.append(f"PSI {psi:.2f} shows an acceptably stable "
                       "population.")

    if calibration_error is not None:
        if calibration_error > CALIBRATION_ERR_MAX:
            hold(f"Calibration error {calibration_error:.3f} exceeds "
                 f"{CALIBRATION_ERR_MAX:.3f}; recalibrate before use.")
        else:
            reasons.append(f"Calibration error {calibration_error:.3f} "
                           "within tolerance.")

    return GateDecision(decision=decision, reasons=reasons)
