import pytest

from capplanner import gpu_cost


def test_normalize_row_derives_billed_cost():
    row = gpu_cost.normalize_billing_row({
        "provider": "AWS", "service": "gpu-h100",
        "usage_hours": 100, "unit_cost_usd": 2.50,
    })
    assert row["provider"] == "aws"
    assert row["billed_cost_usd"] == 250.0


def test_normalize_row_keeps_given_billed_cost():
    row = gpu_cost.normalize_billing_row({
        "provider": "gcp", "service": "tpu-v5",
        "usage_hours": 40, "unit_cost_usd": 3.0, "billed_cost_usd": 115.0,
    })
    assert row["billed_cost_usd"] == 115.0


def test_normalize_row_rejects_bad_provider():
    with pytest.raises(ValueError):
        gpu_cost.normalize_billing_row({
            "provider": "oracle", "service": "gpu",
            "usage_hours": 10, "unit_cost_usd": 1.0,
        })


def test_normalize_row_rejects_negative_usage():
    with pytest.raises(ValueError):
        gpu_cost.normalize_billing_row({
            "provider": "azure", "service": "gpu",
            "usage_hours": -5, "unit_cost_usd": 1.0,
        })


def test_measured_unit_cost_uses_measured_hours():
    # $250 billed for 100 measured hours = $2.50 per used GPU hour.
    assert gpu_cost.measured_unit_cost(250.0, 100) == 2.5
    # Same bill, only 50 measured hours: idle capacity doubles unit cost.
    assert gpu_cost.measured_unit_cost(250.0, 50) == 5.0


def test_measured_unit_cost_rejects_zero_hours():
    with pytest.raises(ValueError):
        gpu_cost.measured_unit_cost(100.0, 0)


def test_cost_per_job():
    assert gpu_cost.cost_per_job(1000.0, 250) == 4.0
    with pytest.raises(ValueError):
        gpu_cost.cost_per_job(1000.0, 0)


def test_cost_per_million_tokens():
    # $500 for 2,000,000 tokens = $250 per 1M tokens.
    assert gpu_cost.cost_per_million_tokens(500.0, 2_000_000) == 250.0
    with pytest.raises(ValueError):
        gpu_cost.cost_per_million_tokens(500.0, 0)


def test_required_accelerator_hours_with_headroom():
    need = gpu_cost.required_accelerator_hours(1000, 0.5, headroom=0.25)
    assert need["base_gpu_hours"] == 500.0
    assert need["planned_gpu_hours"] == pytest.approx(666.67, abs=0.01)
    assert need["headroom_hours"] == pytest.approx(166.67, abs=0.01)


def test_required_accelerator_hours_rejects_bad_headroom():
    with pytest.raises(ValueError):
        gpu_cost.required_accelerator_hours(100, 1.0, headroom=1.0)


def test_reconcile_within_tolerance():
    result = gpu_cost.reconcile_to_finance(1005.0, 1000.0)
    assert result["variance_usd"] == 5.0
    assert result["variance_fraction"] == 0.005
    assert result["reconciled"] is True


def test_reconcile_outside_tolerance_is_not_trusted():
    result = gpu_cost.reconcile_to_finance(1100.0, 1000.0)
    assert result["variance_fraction"] == 0.1
    assert result["reconciled"] is False


def test_unit_economics_roll_up():
    result = gpu_cost.unit_economics(
        [
            {"provider": "aws", "service": "gpu-h100",
             "usage_hours": 100, "unit_cost_usd": 2.50},
            {"provider": "gcp", "service": "tpu-v5",
             "usage_hours": 40, "unit_cost_usd": 3.0},
        ],
        measured_gpu_hours=120, jobs=370, tokens=1_000_000,
        finance_total_usd=370.0,
    )
    assert result["total_billed_usd"] == 370.0
    assert result["cost_per_gpu_hour_usd"] == pytest.approx(3.0833, abs=0.001)
    assert result["cost_per_job_usd"] == 1.0
    assert result["cost_per_million_tokens_usd"] == 370.0
    assert result["cost_by_provider_usd"] == {"aws": 250.0, "gcp": 120.0}
    assert result["reconciliation"]["reconciled"] is True
    assert result["rows"] == 2


def test_unit_economics_rejects_empty_rows():
    with pytest.raises(ValueError):
        gpu_cost.unit_economics([], 10, 5, 1000)
