"""End-to-end demo: KPI dashboard, funnel, A/B test, DiD, IVR, root cause."""

from member_ops.data import generate
from member_ops import kpis, funnel, experiments, ivr, rootcause


def _fmt_p(p):
    return "<0.001" if p < 0.001 else "%.3g" % p


def main():
    members, contacts = generate()
    print("=== MEMBER EXPERIENCE OPERATIONS — KPI DASHBOARD ===")
    print("members: %d   contacts: %d   weeks: 12" % (len(members), len(contacts)))
    dash = kpis.kpi_dashboard(contacts, len(members))
    for key, value in dash.items():
        if value is None:
            print("  %-26s n/a" % key)
        elif isinstance(value, float):
            print("  %-26s %.3f" % (key, value))
        else:
            print("  %-26s %s" % (key, value))

    print("\n=== FUNNEL ===")
    for stage, count, share in funnel.funnel(contacts):
        print("  %-26s %5d  %6.1f%%" % (stage, count, 100 * share))
    print("  repeat-contact rate: %.3f"
          % funnel.repeat_contact_rate(contacts))

    print("\n=== SEGMENTS BY PRODUCT ===")
    for product, row in funnel.segment_table(contacts, by="product").items():
        print("  %-12s n=%4d  resolution %.3f  FCR %.3f  CSAT %.2f  effort %.2f  AHT %.0fs"
              % (product, row["n"], row["resolution_rate"], row["fcr_rate"],
                 row["csat_mean"], row["effort_mean"], row["aht_sec"]))

    print("\n=== A/B TEST — NEW AGENT TOOLING (weeks 7-12, agent-handled) ===")
    for metric in ("first_contact_resolution", "handle_time_sec", "escalated"):
        r = experiments.ab_test(contacts, metric=metric, weeks=range(7, 13))
        print("  %-28s diff %+0.3f  p=%s  95%% CI [%+.3f, %+.3f]  (n=%d/%d)"
              % (metric, r["diff"], _fmt_p(r["p"]), r["ci_low"], r["ci_high"],
                 r["n_control"], r["n_treatment"]))
    srm = experiments.srm_check([experiments.ab_test(
        contacts, weeks=range(7, 13))["n_control"],
        experiments.ab_test(contacts, weeks=range(7, 13))["n_treatment"]])
    print("  SRM check: chi2=%.2f p=%.3f" % (srm["chi2"], srm["p"]))

    print("\n=== QUASI-EXPERIMENT — IVR REDESIGN, LENDING vs OTHERS (DiD) ===")
    # Containment is only defined for self-serve contacts, so the DiD runs
    # on IVR/chatbot contacts; running it on all contacts would dilute the
    # lift by the self-serve share.
    ss_contacts = [c for c in contacts if c["channel"] in ("ivr", "chatbot")]
    did = experiments.did_estimate(ss_contacts, treated_group="lending",
                                   metric="contained")
    print("  DiD containment lift: %+.3f  95%% CI [%+.3f, %+.3f]" %
          (did["did"], did["ci_low"], did["ci_high"]))
    print("  lending containment pre %.3f -> post %.3f; others pre %.3f -> post %.3f"
          % (did["treated_pre"], did["treated_post"],
             did["control_pre"], did["control_post"]))

    print("\n=== IVR / CONVERSATIONAL AI EVALUATION ===")
    rep = ivr.ivr_report(contacts)
    print("  containment %.3f  deflection %.3f  fallback %.3f"
          % (rep["containment_rate"], rep["deflection_rate"], rep["fallback_rate"]))
    for intent, row in rep["task_completion_by_intent"].items():
        print("  %-15s n=%4d  containment %.3f  resolution %.3f"
              % (intent, row["n"], row["containment_rate"], row["resolution_rate"]))
    for ch, row in rep["effort_by_channel"].items():
        print("  effort %-8s n=%4d  mean %.2f" % (ch, row["n"], row["effort_mean"]))

    print("\n=== ROOT CAUSE — TOP FRICTION DRIVERS ===")
    for intent, n, share, cum in rootcause.friction_pareto(contacts)[:4]:
        print("  %-15s unresolved %4d  share %.1f%%  cumulative %.1f%%"
              % (intent, n, 100 * share, 100 * cum))
    for intent, n, share in rootcause.repeat_contact_drivers(contacts):
        print("  repeat-driver %-12s contacts %4d (%.1f%% of repeat contacts)"
              % (intent, n, 100 * share))


if __name__ == "__main__":
    main()
