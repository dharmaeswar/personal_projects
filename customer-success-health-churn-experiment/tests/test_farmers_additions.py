"""Tests for the Farmers addition: lead optimization (conversion model,
channel economics, prioritization)."""
import pytest

from customer_success import lead_optimization


@pytest.fixture(scope="module")
def leads():
    return lead_optimization.generate_leads()


@pytest.fixture(scope="module")
def scored(leads):
    return lead_optimization.score_leads(leads)


def test_lead_generation_is_deterministic():
    a = lead_optimization.generate_leads()
    b = lead_optimization.generate_leads()
    assert a == b
    assert len(a) == 3000
    assert set(lead["channel"] for lead in a) == set(lead_optimization.CHANNELS)


def test_conversion_model_beats_chance(scored):
    assert scored["held_out"]["auc"] > 0.60
    assert scored["held_out"]["n"] == 750  # 25% of 3000 held out
    assert all(0.0 <= p <= 1.0 for p in scored["probs"])


def test_channel_economics_sums_to_totals(leads, scored):
    econ = lead_optimization.channel_economics(leads, scored["probs"])
    assert sum(v["leads"] for v in econ.values()) == 3000
    assert sum(v["conversions"] for v in econ.values()) == sum(
        1 for lead in leads if lead["converted"]
    )
    for channel, v in econ.items():
        assert v["cost_per_lead"] == lead_optimization.COST_PER_LEAD[channel]
        assert v["total_cost"] == round(v["leads"] * v["cost_per_lead"], 2)
        if v["conversions"]:
            assert v["cost_per_acquisition"] == round(
                v["total_cost"] / v["conversions"], 2)
        assert 0.0 <= v["conversion_rate"] <= 1.0


def test_agent_channel_converts_best(leads, scored):
    econ = lead_optimization.channel_economics(leads, scored["probs"])
    assert econ["Agent"]["conversion_rate"] > econ["Digital"]["conversion_rate"]


def test_prioritization_captures_more_than_its_share(leads, scored):
    top = lead_optimization.prioritize_leads(leads, scored["probs"], capacity=300)
    assert len(top["top_lead_ids"]) == 300
    assert len(set(top["top_lead_ids"])) == 300
    # 10% of leads should capture clearly more than 10% of expected conversions
    # (random would capture ~10%; the seeded run captures 14.4%).
    assert top["capture_share"] > 0.13
    assert top["expected_premium"] > 0
    assert top["followup_cost"] > 0
