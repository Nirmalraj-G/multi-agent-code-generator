from src.agents.testing_agent import Scenario, ScenarioReport, ScenarioResult
from src.features.conversion_hints import explain_difference, explain_failures, hints_for


def test_floor_division_hint_for_cpp():
    text = hints_for("python", "cpp", "print(a // b, a % b)")
    assert "floor_div" in text and "long long" in text


def test_floor_division_hint_for_java():
    assert "Math.floorDiv" in hints_for("python", "java", "x = a // b")


def test_floor_division_hint_for_javascript():
    assert "Math.floor" in hints_for("python", "javascript", "print(a % b)")


def test_percent_string_formatting_is_not_arithmetic():
    assert "floor" not in hints_for("python", "cpp", 'print("%d" % n)')


def test_empty_split_hint_for_javascript():
    assert "trim" in hints_for("python", "javascript", "nums = input().split()")


def test_no_hints_when_nothing_applies():
    assert hints_for("python", "cpp", "print('hello')") == ""


def test_truncating_division_hint_for_python_target():
    assert "trunc_div" in hints_for("cpp", "python", "int q = a / b;")


def test_trunc_hint_for_javascript_target():
    assert "Math.trunc" in hints_for("java", "javascript", "int q = a / b;")
    


def test_float_printing_hint_for_javascript():
    assert "pyFloat" in hints_for("python", "javascript", "x = float(input())\nprint(x * 2)")


def test_true_division_triggers_the_float_hint():
    assert "pyFloat" in hints_for("python", "javascript", "print(a / b)")


def test_float_hint_for_cpp_is_generic():
    text = hints_for("python", "cpp", "x = float(input())\nprint(x)")
    assert "decimal point" in text and "pyFloat" not in text


def test_floor_division_alone_does_not_trigger_the_float_hint():
    assert "pyFloat" not in hints_for("python", "javascript", "print(a // b)")
    


def _failing(expected, actual, **extra):
    scenario = Scenario(name="t", input="1 2", expected_output=expected)
    return ScenarioResult(scenario=scenario, passed=False, actual_output=actual, **extra)


def test_whole_float_losing_its_dot_zero_is_explained():
    note = explain_difference("4.0\n", "4\n")
    assert note and "'4.0'" in note and ".0" in note


def test_other_differences_are_not_explained_as_formatting():
    assert explain_difference("4.0", "5") is None
    assert explain_difference("1 2", "1") is None


def test_infinity_and_nan_are_explained():
    assert explain_difference("inf nan", "Infinity NaN")


def test_explain_failures_lists_formatting_problems_only():
    report = ScenarioReport(results=[_failing("4.0", "4"), _failing("7", "8")])
    text = explain_failures(report)
    assert "'4.0'" in text and "'7'" not in text
    assert "do NOT change the arithmetic" in text


def test_explain_failures_is_empty_without_formatting_problems():
    assert explain_failures(ScenarioReport(results=[_failing("7", "8")])) == ""


def test_explain_failures_skips_crashes():
    report = ScenarioReport(results=[_failing("4.0", "4", stderr="boom", exit_code=1)])
    assert explain_failures(report) == ""


def test_js_float_hint_explains_the_flag_pattern():
    text = hints_for("python", "javascript", "x = float(input())\nprint(x * 2)")
    assert "resultIsFloat" in text and "Math.trunc" in text