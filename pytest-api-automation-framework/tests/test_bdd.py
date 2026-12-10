"""Tests for qaops.bdd: parsing, step mapping, groups, retries, JUnit."""
import xml.etree.ElementTree as ET

import pytest

from qaops.bdd import junit_xml, parse_feature, run_scenarios, summarize

FEATURE = """
# member portal checks (synthetic)
Feature: Member portal sign-in

  @smoke @regression
  Scenario: Member signs in with valid credentials
    Given the sign-in page is open
    When the member enters user "ada" and password "s3cret"
    Then the dashboard heading is "Welcome, ada"
    And the session banner is visible

  @regression
  Scenario: Locked account is rejected
    Given the sign-in page is open
    When the member enters user "locked" and password "s3cret"
    Then an error "account locked" is shown
"""


def _defs():
    def open_page(ctx):
        ctx["page"] = "sign-in"

    def enter(ctx, user, password):
        assert ctx["page"] == "sign-in"
        ctx["user"] = user
        ctx["locked"] = user == "locked"

    def heading(ctx, expected):
        assert not ctx["locked"]
        assert expected == f"Welcome, {ctx['user']}"

    def banner(ctx):
        assert ctx["user"]

    def error(ctx, expected):
        assert ctx["locked"] and expected == "account locked"

    return {
        r"the sign-in page is open": open_page,
        r'the member enters user "([^"]+)" and password "([^"]+)"': enter,
        r'the dashboard heading is "([^"]+)"': heading,
        r"the session banner is visible": banner,
        r'an error "([^"]+)" is shown': error,
    }


def test_parse_feature_names_tags_and_steps():
    feature = parse_feature(FEATURE)
    assert feature.name == "Member portal sign-in"
    assert [s.name for s in feature.scenarios] == [
        "Member signs in with valid credentials",
        "Locked account is rejected"]
    assert feature.scenarios[0].tags == ("smoke", "regression")
    assert feature.scenarios[1].tags == ("regression",)


def test_and_inherits_previous_keyword():
    feature = parse_feature(FEATURE)
    keywords = [s.keyword for s in feature.scenarios[0].steps]
    assert keywords == ["Given", "When", "Then", "Then"]


def test_parse_rejects_malformed_input():
    with pytest.raises(ValueError):
        parse_feature("Scenario: orphan\n  Given a step")
    with pytest.raises(ValueError):
        parse_feature("Feature: empty")
    with pytest.raises(ValueError):
        parse_feature("Feature: x\n  Scenario: y\n    And a step")
    with pytest.raises(ValueError):
        parse_feature("Feature: x\n  Scenario: y\n    Bogus line")


def test_run_all_scenarios_pass():
    results = run_scenarios(parse_feature(FEATURE), _defs())
    assert [r.status for r in results] == ["passed", "passed"]
    summary = summarize(results)
    assert summary["passed"] == 2 and summary["gate_pass"] is True


def test_include_tags_acts_like_a_group_filter():
    results = run_scenarios(parse_feature(FEATURE), _defs(),
                            include_tags={"smoke"})
    assert [r.status for r in results] == ["passed", "skipped"]
    assert results[1].attempts == 0


def test_exclude_tags_skips_matching_scenarios():
    results = run_scenarios(parse_feature(FEATURE), _defs(),
                            exclude_tags={"regression"})
    assert [r.status for r in results] == ["skipped", "skipped"]


def test_undefined_step_is_reported_not_passed():
    defs = _defs()
    del defs[r"the session banner is visible"]
    results = run_scenarios(parse_feature(FEATURE), defs)
    assert results[0].status == "undefined"
    assert "session banner" in results[0].error
    assert summarize(results)["gate_pass"] is False


def test_failed_assertion_reports_error():
    defs = _defs()
    defs[r'the dashboard heading is "([^"]+)"'] = (
        lambda ctx, expected: (_ for _ in ()).throw(
            AssertionError("heading mismatch")))
    results = run_scenarios(parse_feature(FEATURE), defs)
    assert results[0].status == "failed"
    assert "heading mismatch" in results[0].error


def test_retry_recovers_flaky_scenario_and_flags_it():
    calls = {"n": 0}

    def flaky_banner(ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            raise AssertionError("banner not rendered yet")

    defs = _defs()
    defs[r"the session banner is visible"] = flaky_banner
    results = run_scenarios(parse_feature(FEATURE), defs, retries=1)
    assert results[0].status == "passed" and results[0].attempts == 2
    assert summarize(results)["flaky"] == [
        "Member signs in with valid credentials"]


def test_no_retry_by_default():
    defs = _defs()
    defs[r"the session banner is visible"] = (
        lambda ctx: (_ for _ in ()).throw(AssertionError("nope")))
    results = run_scenarios(parse_feature(FEATURE), defs, retries=0)
    assert results[0].status == "failed" and results[0].attempts == 1


def test_each_attempt_gets_a_fresh_context():
    seen = []

    def open_page(ctx):
        seen.append(dict(ctx))
        ctx["page"] = "sign-in"

    defs = _defs()
    defs[r"the sign-in page is open"] = open_page
    run_scenarios(parse_feature(FEATURE), defs)
    assert seen == [{}, {}]


def test_junit_xml_shape_for_jenkins():
    defs = _defs()
    del defs[r"the session banner is visible"]
    results = run_scenarios(parse_feature(FEATURE), defs,
                            include_tags={"regression"})
    root = ET.fromstring(junit_xml(results, suite_name="member-portal"))
    assert root.tag == "testsuite"
    assert root.attrib["name"] == "member-portal"
    assert root.attrib["tests"] == "2"
    assert root.attrib["failures"] == "1"
    cases = root.findall("testcase")
    assert cases[0].attrib["classname"] == "Member portal sign-in"
    assert cases[0].find("failure") is not None
    assert cases[1].find("failure") is None


def test_junit_xml_marks_skipped():
    results = run_scenarios(parse_feature(FEATURE), _defs(),
                            include_tags={"smoke"})
    root = ET.fromstring(junit_xml(results))
    assert root.attrib["skipped"] == "1"
    assert root.findall("testcase")[1].find("skipped") is not None
