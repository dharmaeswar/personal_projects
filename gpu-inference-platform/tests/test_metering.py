from inference_platform.metering import Meter, UsageRecord


def record(meter, rid, tenant, model, gpu_seconds, tokens, provider="aws"):
    meter.record(UsageRecord(rid, tenant, model, gpu_seconds, tokens, provider))


def test_negative_usage_rejected():
    meter = Meter()
    try:
        record(meter, "r1", "acme", "llama-8b", -1.0, 10)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_usage_by_tenant():
    meter = Meter()
    record(meter, "r1", "acme", "llama-8b", 10.0, 100)
    record(meter, "r2", "acme", "llama-8b", 5.0, 50)
    record(meter, "r3", "globex", "mistral-7b", 20.0, 200)
    totals = meter.usage_by_tenant()
    assert totals["acme"] == {"gpu_seconds": 15.0, "tokens": 150, "requests": 2}
    assert totals["globex"]["requests"] == 1


def test_billing_lines_priced():
    meter = Meter(gpu_second_price_usd=0.01, token_price_usd=0.001)
    record(meter, "r1", "acme", "llama-8b", 100.0, 1000)
    lines = meter.billing_lines()
    assert len(lines) == 1
    # 100 * 0.01 + 1000 * 0.001 = 1.0 + 1.0 = 2.0
    assert lines[0].amount_usd == 2.0
    assert lines[0].tenant == "acme"


def test_billing_groups_by_tenant_and_model():
    meter = Meter()
    record(meter, "r1", "acme", "llama-8b", 10.0, 100)
    record(meter, "r2", "acme", "mistral-7b", 10.0, 100)
    record(meter, "r3", "globex", "llama-8b", 10.0, 100)
    assert len(meter.billing_lines()) == 3


def test_total_amount_sums_lines():
    meter = Meter(gpu_second_price_usd=0.01, token_price_usd=0.0)
    record(meter, "r1", "acme", "llama-8b", 100.0, 0)
    record(meter, "r2", "globex", "mistral-7b", 50.0, 0)
    assert meter.total_amount_usd() == 1.5


def test_empty_meter_bills_zero():
    meter = Meter()
    assert meter.billing_lines() == []
    assert meter.total_amount_usd() == 0.0
    assert meter.usage_by_model() == {}
