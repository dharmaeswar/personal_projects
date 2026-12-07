"""Business-question briefs: turn a stakeholder question into the right analysis.

A BI consultant's core job is translating a business question into just the
right analysis and sharing the answer as a written report. Each brief below
does exactly that: it takes a plain-language question, picks the analysis
that answers it, and writes a short Markdown report with the numbers that
support the answer. Every figure comes from valid transactions only; invalid
rows are excluded from the analysis and named in the caveat line.
"""

import os

CAVEAT = ("All figures use valid transactions only. Invalid rows are excluded "
          "from every number here and listed in dashboards/exceptions.csv.")


def channel_growth(valid):
    """Per-channel volume, first half of the period vs second half.

    Returns a list of dicts sorted by growth (percent change) descending.
    ``change_pct`` is None when a channel has no first-half volume.
    """
    months = sorted({d["month"] for d in valid})
    if not months:
        return []
    split = (len(months) + 1) // 2
    first, second = set(months[:split]), set(months[split:])
    agg = {}
    for d in valid:
        c = agg.setdefault(d["channel"], {"first": 0.0, "second": 0.0})
        if d["month"] in first:
            c["first"] += d["amount"]
        elif d["month"] in second:
            c["second"] += d["amount"]
    out = []
    for channel in sorted(agg):
        c = agg[channel]
        change = (None if c["first"] == 0
                  else round((c["second"] - c["first"]) / c["first"] * 100, 2))
        out.append({"channel": channel, "first_half": round(c["first"], 2),
                    "second_half": round(c["second"], 2), "change_pct": change})
    out.sort(key=lambda r: (r["change_pct"] is None, -(r["change_pct"] or 0)))
    return out


def segment_share(valid, account_client, segments):
    """Per-segment share of valid volume, sorted by volume descending."""
    totals = {}
    counts = {}
    for d in valid:
        client = account_client.get(d["account_id"])
        segment = segments.get(client, "UNKNOWN")
        totals[segment] = totals.get(segment, 0.0) + d["amount"]
        counts[segment] = counts.get(segment, 0) + 1
    total = sum(totals.values())
    out = []
    for segment in sorted(totals, key=lambda s: -totals[s]):
        out.append({"segment": segment, "volume": round(totals[segment], 2),
                    "txn_count": counts[segment],
                    "share_pct": round(totals[segment] / total * 100, 2)
                    if total else 0.0})
    return out


def slowest_ops(ops):
    """Operations event types by mean resolution days, slowest first."""
    agg = {}
    for o in ops:
        a = agg.setdefault(o["event_type"], {"count": 0, "days": 0.0})
        a["count"] += o["count"]
        a["days"] += o["count"] * o["avg_resolution_days"]
    out = []
    for event_type in sorted(agg, key=lambda t: -(agg[t]["days"] / agg[t]["count"])):
        a = agg[event_type]
        out.append({"event_type": event_type, "count": a["count"],
                    "avg_resolution_days": round(a["days"] / a["count"], 2)})
    return out


def build_briefs(valid, account_client, segments, ops):
    """Build the three seeded business-question briefs."""
    briefs = []
    growth = channel_growth(valid)
    if growth and growth[0]["change_pct"] is not None:
        top = growth[0]
        answer = (f"{top['channel']} is growing fastest: volume rose "
                  f"{top['change_pct']:+.2f}% from the first half of the "
                  f"period to the second half.")
    else:
        answer = "Insufficient data — no valid transactions to compare periods."
    findings = [
        f"{g['channel']}: ${g['first_half']:,.2f} -> ${g['second_half']:,.2f} "
        f"({g['change_pct']:+.2f}%)" if g["change_pct"] is not None
        else f"{g['channel']}: ${g['first_half']:,.2f} -> ${g['second_half']:,.2f} "
             f"(no first-half volume)"
        for g in growth
    ]
    briefs.append({"slug": "fastest-growing-channel",
                   "question": "Which channel is growing fastest?",
                   "answer": answer, "findings": findings, "caveat": CAVEAT})

    share = segment_share(valid, account_client, segments)
    if share:
        top = share[0]
        answer = (f"{top['segment']} drives volume: ${top['volume']:,.2f} "
                  f"({top['share_pct']:.2f}% of valid volume) across "
                  f"{top['txn_count']} transactions.")
    else:
        answer = "Insufficient data — no valid transactions to split by segment."
    findings = [f"{s['segment']}: ${s['volume']:,.2f} ({s['share_pct']:.2f}%, "
                f"{s['txn_count']} txns)" for s in share]
    briefs.append({"slug": "segment-volume-driver",
                   "question": "Which client segment drives volume?",
                   "answer": answer, "findings": findings, "caveat": CAVEAT})

    slow = slowest_ops(ops)
    if slow:
        top = slow[0]
        answer = (f"{top['event_type']} takes longest to resolve: "
                  f"{top['avg_resolution_days']:.2f} days on average across "
                  f"{top['count']} events.")
    else:
        answer = "Insufficient data — no operations events recorded."
    findings = [f"{o['event_type']}: {o['avg_resolution_days']:.2f} days avg "
                f"({o['count']} events)" for o in slow]
    briefs.append({"slug": "slowest-operations",
                   "question": "Where are operations delays longest?",
                   "answer": answer, "findings": findings, "caveat": CAVEAT})
    return briefs


def render_markdown(brief):
    """Render one brief as a short written report."""
    lines = [f"# {brief['question']}", "",
             f"**Answer:** {brief['answer']}", "",
             "## Evidence"]
    lines += [f"- {f}" for f in brief["findings"]]
    lines += ["", f"*{brief['caveat']}*"]
    return "\n".join(lines) + "\n"


def write_briefs(out_dir, briefs):
    """Write each brief to <out_dir>/<slug>.md; return written filenames."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for brief in briefs:
        path = os.path.join(out_dir, brief["slug"] + ".md")
        with open(path, "w") as f:
            f.write(render_markdown(brief))
        written.append(os.path.basename(path))
    return sorted(written)
