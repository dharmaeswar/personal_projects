"""Tests for the synthetic transcriptomics module and its agent tool."""

from clinical_agent.agent import Agent
from clinical_agent.evals import run_evals
from clinical_agent.genomics import (GENES, differential_expression,
                                     expression_quality, generate_expression,
                                     pathway_summary, top_markers)
from clinical_agent.tools import ToolServer


def test_expression_table_is_deterministic():
    first = generate_expression()
    second = generate_expression()
    assert first == second
    assert len(first) == len(GENES) * 24
    groups = {row["group"] for row in first}
    assert groups == {"case", "control"}


def test_expression_table_covers_all_genes_and_samples():
    rows = generate_expression()
    genes = {row["gene"] for row in rows}
    assert genes == {gene for gene, _ in GENES}
    case_samples = {row["sample"] for row in rows if row["group"] == "case"}
    control_samples = {
        row["sample"] for row in rows if row["group"] == "control"
    }
    assert len(case_samples) == 12
    assert len(control_samples) == 12


def test_differential_expression_sorted_by_abs_log2fc():
    de = differential_expression()
    assert len(de) == len(GENES)
    magnitudes = [abs(row["log2fc"]) for row in de]
    assert magnitudes == sorted(magnitudes, reverse=True)


def test_known_shifted_genes_are_significant():
    de = {row["gene"]: row for row in differential_expression()}
    assert de["IL6"]["log2fc"] > 1.0
    assert de["IL6"]["significant"] is True
    assert de["BRCA1"]["log2fc"] < -1.0
    assert de["BRCA1"]["significant"] is True


def test_unshifted_genes_stay_near_zero():
    de = {row["gene"]: row for row in differential_expression()}
    assert abs(de["MYC"]["log2fc"]) < 1.0
    assert abs(de["APOE"]["log2fc"]) < 1.0


def test_top_markers_returns_n_in_order():
    markers = top_markers(n=5)
    assert len(markers) == 5
    assert markers[0]["gene"] == "IL6"
    assert all(m["gene"] in {g for g, _ in GENES} for m in markers)


def test_pathway_summary_covers_all_pathways():
    summary = pathway_summary()
    assert {s["pathway"] for s in summary} == {
        "DNA repair",
        "Inflammation",
        "Lipid metabolism",
        "Cell cycle",
    }
    for row in summary:
        assert row["n_genes"] == 6
        assert 0 <= row["n_significant"] <= 6


def test_inflammation_leads_pathway_ranking():
    summary = pathway_summary()
    assert summary[0]["pathway"] == "Inflammation"


def test_expression_quality_flags():
    quality = expression_quality()
    assert quality["n_genes"] == len(GENES)
    assert quality["n_samples"] == 24
    assert quality["n_rows"] == len(GENES) * 24
    assert quality["missing_values"] == 0
    assert isinstance(quality["low_count_genes"], list)


def test_transcriptomics_tool_returns_full_shape():
    result = ToolServer().call("analyze_transcriptomics")
    assert result["n_genes_tested"] == len(GENES)
    assert result["n_significant"] >= 2
    assert len(result["top_markers"]) == 5
    assert len(result["pathways"]) == 4
    assert result["quality"]["n_genes"] == len(GENES)


def test_agent_routes_genomics_requests_to_tool():
    agent = Agent()
    result = agent.run("Which genes show differential expression?")
    assert "analyze_transcriptomics" in result["tools_used"]
    assert "Transcriptomics reviewed" in result["answer"]
    assert "24 genes tested" in result["answer"]


def test_agent_routes_biomarker_requests_to_tool():
    agent = Agent()
    result = agent.run("Summarize the top biomarker genes and pathways.")
    assert "analyze_transcriptomics" in result["tools_used"]
    assert "top marker IL6" in result["answer"]


def test_genomics_tool_calls_stay_inside_step_budget():
    agent = Agent()
    result = agent.run(
        "Summarize the top biomarker genes and pathways for this cohort.",
        patient_id="P-1001",
    )
    assert len(result["tools_used"]) <= 6


def test_all_eval_cases_pass_including_genomics():
    results = run_evals()
    assert len(results) == 8
    failed = [r for r in results if not r["passed"]]
    assert failed == []
