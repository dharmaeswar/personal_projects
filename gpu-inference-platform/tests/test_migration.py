from inference_platform.migration import CompatAdapter, DualRouter


def test_all_legacy_at_zero_fraction():
    router = DualRouter(workers_ai_fraction=0.0)
    assert all(router.route("r%d" % i).target == "legacy" for i in range(5))


def test_all_workers_ai_at_full_fraction():
    router = DualRouter(workers_ai_fraction=1.0)
    assert all(router.route("r%d" % i).target == "workers-ai" for i in range(5))


def test_quarter_fraction_routes_every_fourth():
    router = DualRouter(workers_ai_fraction=0.25)
    targets = [router.route("r%d" % i).target for i in range(8)]
    assert targets.count("workers-ai") == 2
    assert targets[3] == "workers-ai"
    assert targets[7] == "workers-ai"


def test_shadow_flag_at_quarter_fraction():
    router = DualRouter(workers_ai_fraction=0.0, shadow_fraction=0.25)
    shadowed = [router.route("r%d" % i).shadowed for i in range(8)]
    assert shadowed.count(True) == 2


def test_invalid_fractions_rejected():
    for kwargs in ({"workers_ai_fraction": 1.5}, {"shadow_fraction": -0.1}):
        try:
            DualRouter(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError for %s" % kwargs)


def test_fallback_goes_to_legacy_and_counts():
    router = DualRouter(workers_ai_fraction=1.0)
    decision = router.route("r1")
    assert decision.target == "workers-ai"
    fallback = router.on_workers_ai_error(decision)
    assert fallback.target == "legacy"
    assert fallback.fallback is True
    assert router.fallbacks == 1


def test_shadow_mismatch_counted():
    router = DualRouter()
    router.record_shadow_result(matched=True)
    router.record_shadow_result(matched=False)
    assert router.shadow_mismatches == 1


def test_promote_caps_at_one():
    router = DualRouter(workers_ai_fraction=0.9)
    router.promote(step=0.5)
    assert router.workers_ai_fraction == 1.0


def test_adapter_renames_fields_without_losing_any():
    request = {"input": "hello", "model_version": "v3", "temperature": 0.7}
    translated = CompatAdapter.translate(request)
    assert translated == {"inputs": "hello", "version": "v3",
                          "temperature": 0.7}
    assert CompatAdapter.round_trip_ok(request)


def test_adapter_keeps_field_count():
    # Translation renames fields; it must never drop one.
    translated = CompatAdapter.translate({"input": "x", "extra": 1})
    assert len(translated) == 2
    assert set(translated) == {"inputs", "extra"}
