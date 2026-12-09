from hybrid_search.attack_coverage import (
    AttackChain,
    AttackStep,
    build_demo_chains,
    measure_coverage,
)


def test_demo_chains_build():
    chains = build_demo_chains()
    assert len(chains) == 2
    assert chains[0].chain_id == "CHAIN-01"
    assert chains[0].tactics() == ["Initial Access", "Credential Access", "Persistence"]


def test_unknown_tactic_rejected():
    try:
        AttackStep("Mind Control", "T9999", "read minds")
    except ValueError as exc:
        assert "unknown tactic" in str(exc)
    else:
        raise AssertionError("expected ValueError for unknown tactic")


def test_vpn_chain_is_partly_covered():
    chain = build_demo_chains()[0]
    report = measure_coverage(chain)
    assert report.total_steps == 3
    # Two steps ground in the VPN docs; the "keep the session alive"
    # step shares only the word "vpn" with the corpus and falls below
    # the 0.30 grounding bar, so it is flagged uncovered.
    assert report.covered_steps == 2
    assert report.coverage == 2 / 3
    assert [s.technique for s in report.uncovered_steps()] == ["T1078.004"]
    assert report.prioritized_scenarios() == [
        "Persistence / T1078.004: keep the stolen VPN session alive"
    ]
    assert all(s.best_doc is not None for s in report.steps if s.covered)


def test_container_escape_chain_has_no_grounding():
    chain = build_demo_chains()[1]
    report = measure_coverage(chain)
    assert report.total_steps == 3
    # The IT-support corpus says nothing about container escape, so all
    # three steps score uncovered — the whole chain is new-scenario work.
    assert report.covered_steps == 0
    assert report.coverage == 0.0
    assert [s.technique for s in report.uncovered_steps()] == [
        "T1190", "T1059.003", "T1611",
    ]
    assert report.coverage_by_tactic()["Privilege Escalation"] == 0.0
    assert report.prioritized_scenarios()[0].startswith("Initial Access")


def test_coverage_by_tactic_is_per_tactic():
    chain = build_demo_chains()[0]
    report = measure_coverage(chain)
    by_tactic = report.coverage_by_tactic()
    assert by_tactic == {
        "Initial Access": 1.0,
        "Credential Access": 1.0,
        "Persistence": 0.0,
    }


def test_prioritized_scenarios_follow_kill_chain_order():
    chain = AttackChain(
        "CHAIN-99", "reversed chain",
        steps=(
            AttackStep("Impact", "T1486", "encrypt the fleet"),
            AttackStep("Initial Access", "T1190", "exploit a public-facing service"),
        ),
    )
    report = measure_coverage(chain)
    scenarios = report.prioritized_scenarios()
    # Initial Access (earlier in the kill chain) comes first, whatever
    # order the steps were listed in.
    assert scenarios[0].startswith("Initial Access")
    assert "T1190" in scenarios[0]


def test_empty_chain_scores_zero():
    report = measure_coverage(AttackChain("CHAIN-00", "empty", steps=()))
    assert report.total_steps == 0
    assert report.coverage == 0.0
    assert report.prioritized_scenarios() == []


def test_gibberish_step_is_uncovered():
    chain = AttackChain(
        "CHAIN-98", "nonsense",
        steps=(AttackStep("Impact", "T1486", "zqxj wobble flibberty gibbet"),),
    )
    report = measure_coverage(chain)
    assert report.covered_steps == 0
    assert report.steps[0].best_doc is None
