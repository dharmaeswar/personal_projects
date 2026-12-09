import os

from tool_test_automation import matlab_check

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLE = os.path.join(HERE, "..", "examples", "control_script.m")

CLEAN = """function out = add_one(x)
    out = x + 1;
    disp(out);
end
"""

UNDEFINED = """function out = scale(x)
    out = x * factor;
end
"""


def _codes(findings):
    return {f["code"] for f in findings}


def test_clean_script_has_no_findings():
    assert matlab_check.check_script(CLEAN) == []


def test_unclosed_if_is_error():
    findings = matlab_check.check_script(
        "function f(x)\n    if x > 0\n        disp(x);\nend\n")
    assert "UNCLOSED_BLOCK" in _codes(findings)
    assert any(f["severity"] == "error" for f in findings)


def test_stray_end_is_error():
    findings = matlab_check.check_script("disp(1);\nend\n")
    assert "STRAY_END" in _codes(findings)


def test_eval_call_is_flagged():
    findings = matlab_check.check_script(
        "function f()\n    eval('disp(1)');\nend\n")
    assert "EVAL_CALL" in _codes(findings)


def test_clear_all_inside_function_is_flagged():
    findings = matlab_check.check_script(
        "function f()\n    clear all;\nend\n")
    assert "CLEAR_ALL" in _codes(findings)


def test_clear_all_outside_function_is_allowed():
    findings = matlab_check.check_script("clear all;\nx = 1;\n")
    assert "CLEAR_ALL" not in _codes(findings)


def test_undefined_variable_is_flagged():
    findings = matlab_check.check_script(UNDEFINED)
    flagged = [f for f in findings
               if f["code"] == "UNDEFINED_VARIABLE"]
    assert [f["message"] for f in flagged] == [
        "variable 'factor' is used but never assigned in this file"]


def test_assigned_names_and_inputs_are_not_flagged():
    findings = matlab_check.check_script(
        "function out = f(a, b)\n"
        "    tmp = a + b;\n"
        "    out = tmp * 2;\n"
        "    for k = 1:3\n"
        "        disp(k);\n"
        "    end\n"
        "end\n")
    assert findings == []


def test_summarize_counts_by_severity():
    findings = matlab_check.check_script(
        "function f(x)\n    if x > 0\n        eval('1');\n")
    summary = matlab_check.summarize(findings)
    assert summary["errors"] == 2  # unclosed if + unclosed function
    assert summary["warnings"] == 1  # eval


def test_seeded_example_has_two_findings():
    with open(EXAMPLE, encoding="utf-8") as fh:
        findings = matlab_check.check_script(fh.read())
    assert sorted(_codes(findings)) == ["EVAL_CALL",
                                        "UNDEFINED_VARIABLE"]
