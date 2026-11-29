"""Report generation: control limits, rule violations, capability."""

from .capability import capability
from .charts import control_limits, out_of_control_points, subgroup_stats
from .rules import apply_rules


def analyse(subgroups, lsl, usl):
    """Full SPC analysis for one lot. Returns a plain dict (JSON-ready)."""
    limits = control_limits(subgroups)
    means = [m for m, _ in subgroup_stats(subgroups)]
    # X-bar sigma estimate: A2 * R-bar / 3, valid for any subgroup size.
    a2 = {2: 1.880, 3: 1.023, 4: 0.729, 5: 0.577, 6: 0.483,
          7: 0.419, 8: 0.373, 9: 0.337, 10: 0.308}[limits["n"]]
    xbar_sigma = a2 * limits["r_bar"] / 3
    rules = apply_rules(means, limits["xbar_bar"], xbar_sigma)
    flat = [v for group in subgroups for v in group]
    cap = capability(flat, lsl, usl, subgroups=subgroups)
    return {
        "subgroups": len(subgroups),
        "subgroup_size": limits["n"],
        "limits": limits,
        "out_of_control": [
            {"subgroup": i, "chart": chart}
            for i, chart in out_of_control_points(subgroups, limits)
        ],
        "rule_violations": {str(k): v for k, v in rules.items() if v},
        "capability": cap,
        "in_control": not out_of_control_points(subgroups, limits)
                      and not any(rules.values()),
    }


def text_report(lot_id, characteristic, unit, analysis):
    """Human-readable one-page report."""
    lim = analysis["limits"]
    cap = analysis["capability"]
    lines = [
        f"SPC report — lot {lot_id}: {characteristic} ({unit})",
        f"Subgroups: {analysis['subgroups']} x {analysis['subgroup_size']}",
        (f"X-bar chart: centre {lim['xbar_bar']:.3f}, "
         f"UCL {lim['xbar_ucl']:.3f}, LCL {lim['xbar_lcl']:.3f}"),
        (f"R chart: centre {lim['r_bar']:.3f}, "
         f"UCL {lim['r_ucl']:.3f}, LCL {lim['r_lcl']:.3f}"),
        f"Capability: Cp {cap['cp']:.2f}, Cpk {cap['cpk']:.2f}, "
        f"Pp {cap['pp']:.2f}, Ppk {cap['ppk']:.2f}",
        f"Status: {'IN CONTROL' if analysis['in_control'] else 'OUT OF CONTROL'}",
    ]
    for hit in analysis["out_of_control"]:
        lines.append(
            f"  Out of control: subgroup {hit['subgroup']} on {hit['chart']} chart")
    for rule, idxs in analysis["rule_violations"].items():
        lines.append(f"  Western Electric rule {rule} fired at subgroups {idxs}")
    return "\n".join(lines)
