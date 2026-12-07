"""Synthetic transcriptomics data for the agent (demo data only).

Seeded, deterministic gene-expression values for a small case/control
cohort: 24 genes across 4 pathways, 12 case samples and 12 control
samples. Nothing here is real genomic data: gene symbols are well-known
public symbols, expression values are generated from a fixed seed, and
the "differential expression" is a plain mean difference with a simple
t-like score, not a real DESeq2/limma analysis. A real RNA-seq table
plugs into the same ``generate_expression`` / ``differential_expression``
interfaces, and its results would flow through the same agent tool.
"""

import math
import random

SEED = 20261207
N_CASE = 12
N_CONTROL = 12

# (gene symbol, pathway). Pathways are broad biology labels, not claims
# about any real experiment.
GENES = [
    ("BRCA1", "DNA repair"),
    ("BRCA2", "DNA repair"),
    ("TP53", "DNA repair"),
    ("ATM", "DNA repair"),
    ("CHEK2", "DNA repair"),
    ("RAD51", "DNA repair"),
    ("IL6", "Inflammation"),
    ("TNF", "Inflammation"),
    ("IL1B", "Inflammation"),
    ("CXCL8", "Inflammation"),
    ("NFKB1", "Inflammation"),
    ("STAT3", "Inflammation"),
    ("APOE", "Lipid metabolism"),
    ("LDLR", "Lipid metabolism"),
    ("PCSK9", "Lipid metabolism"),
    ("APOB", "Lipid metabolism"),
    ("CETP", "Lipid metabolism"),
    ("LPL", "Lipid metabolism"),
    ("CDK4", "Cell cycle"),
    ("CDK6", "Cell cycle"),
    ("CCND1", "Cell cycle"),
    ("RB1", "Cell cycle"),
    ("E2F1", "Cell cycle"),
    ("MYC", "Cell cycle"),
]

PATHWAYS = sorted({pathway for _, pathway in GENES})

# Seeded case/control shifts (log2 fold-change targets) for a handful of
# genes; every other gene has no systematic shift. These are invented
# teaching values, not measured biology.
CASE_SHIFTS = {
    "IL6": 2.1,
    "CXCL8": 1.8,
    "TNF": 1.4,
    "STAT3": 1.1,
    "BRCA1": -1.6,
    "RAD51": -1.2,
    "LDLR": 1.3,
    "CDK6": 1.0,
}


def generate_expression(seed=SEED):
    """Return a seeded expression table.

    Each row: {"gene", "pathway", "group" ("case"/"control"),
    "sample", "value"} where value is a log2-scale count. Deterministic
    for a given seed.
    """
    rng = random.Random(seed)
    base = {gene: rng.uniform(4.0, 10.0) for gene, _ in GENES}
    rows = []
    for gene, pathway in GENES:
        for group, n in (("case", N_CASE), ("control", N_CONTROL)):
            shift = CASE_SHIFTS.get(gene, 0.0) if group == "case" else 0.0
            for i in range(n):
                rows.append(
                    {
                        "gene": gene,
                        "pathway": pathway,
                        "group": group,
                        "sample": f"{group}-{i + 1:02d}",
                        "value": round(base[gene] + shift + rng.gauss(0, 0.3), 3),
                    }
                )
    return rows


def _mean(values):
    return sum(values) / len(values)


def _stdev(values, mean):
    if len(values) < 2:
        return 0.0
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def differential_expression(rows=None):
    """Per-gene case-vs-control summary, sorted by |log2FC| desc.

    Each row: gene, pathway, mean_case, mean_control, log2fc, score
    (a t-like statistic: |log2FC| over the pooled standard error),
    significant (|log2FC| >= 1.0 and |score| >= 2.0).
    """
    rows = generate_expression() if rows is None else rows
    by_gene = {}
    for row in rows:
        by_gene.setdefault(row["gene"], {"case": [], "control": []})
        by_gene[row["gene"]][row["group"]].append(row["value"])
    pathway_of = dict(GENES)
    results = []
    for gene, groups in by_gene.items():
        mean_case = _mean(groups["case"])
        mean_control = _mean(groups["control"])
        log2fc = mean_case - mean_control
        sd_case = _stdev(groups["case"], mean_case)
        sd_control = _stdev(groups["control"], mean_control)
        pooled_se = math.sqrt(
            sd_case ** 2 / len(groups["case"])
            + sd_control ** 2 / len(groups["control"])
        )
        score = log2fc / pooled_se if pooled_se > 0 else 0.0
        results.append(
            {
                "gene": gene,
                "pathway": pathway_of[gene],
                "mean_case": round(mean_case, 3),
                "mean_control": round(mean_control, 3),
                "log2fc": round(log2fc, 3),
                "score": round(score, 3),
                "significant": abs(log2fc) >= 1.0 and abs(score) >= 2.0,
            }
        )
    results.sort(key=lambda r: abs(r["log2fc"]), reverse=True)
    return results


def top_markers(n=5, rows=None):
    """The n most differentially expressed genes by |log2FC|."""
    return differential_expression(rows)[:n]


def pathway_summary(rows=None):
    """Per-pathway roll-up: genes tested, significant hits, mean |log2FC|."""
    de = differential_expression(rows)
    summary = []
    for pathway in PATHWAYS:
        members = [r for r in de if r["pathway"] == pathway]
        summary.append(
            {
                "pathway": pathway,
                "n_genes": len(members),
                "n_significant": sum(1 for r in members if r["significant"]),
                "mean_abs_log2fc": round(
                    _mean([abs(r["log2fc"]) for r in members]), 3
                ),
            }
        )
    summary.sort(key=lambda s: s["mean_abs_log2fc"], reverse=True)
    return summary


def expression_quality(rows=None):
    """Data-quality flags for the expression table."""
    rows = generate_expression() if rows is None else rows
    genes = {row["gene"] for row in rows}
    samples = {row["sample"] for row in rows}
    means = {}
    for row in rows:
        means.setdefault(row["gene"], []).append(row["value"])
    low_count = sorted(
        gene for gene, values in means.items() if _mean(values) < 5.0
    )
    return {
        "n_genes": len(genes),
        "n_samples": len(samples),
        "n_rows": len(rows),
        "missing_values": 0,
        "low_count_genes": low_count,
    }
