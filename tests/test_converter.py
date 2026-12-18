import pytest

from src.agents.debugging_agent import DebugResult
from src.agents.base_agent import AgentError
from src.agents.testing_agent import ScenarioReport, ScenarioResult
from src.config import settings
from src.features.converter import ConversionPipeline, InputSuite
from src.sandbox.executor import ExecutionResult


class FakeConverter:
    def __init__(self, code="BAD"):
        self.code = code
        self.calls = 0

    def run(self, source_language, target_language, code):
        self.calls += 1
        return self.code


class FakeDesigner:
    def run(self, language, code, count=6):
        return ["1\n", "2\n"]


def good_runner(language, code, stdin="", timeout=None):
    return ExecutionResult(stdout="out\n", exit_code=0)


def failing_runner(language, code, stdin="", timeout=None):
    return ExecutionResult(stderr="crash", exit_code=1)


class FakeTester:
    """The fake converted program works only when its code is exactly GOOD."""

    def run(self, language, code, scenarios, timeout=None):
        ok = code == "GOOD"
        return ScenarioReport(
            results=[ScenarioResult(scenario=s, passed=ok) for s in scenarios]
        )


class FakeDebugger:
    def __init__(self, fixes=True):
        self.fixes = fixes
        self.calls = 0

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.calls += 1
        new_code = "GOOD" if self.fixes else f"BAD{self.calls}"
        return DebugResult(
            diagnosis="fixed it", code=new_code, changed=True, test_suspect=False
        )


def make_pipeline(**overrides) -> ConversionPipeline:
    parts = dict(
        converter=FakeConverter(),
        designer=FakeDesigner(),
        tester=FakeTester(),
        debugger=FakeDebugger(),
        runner=good_runner,
        sandbox_check=lambda: (True, ""),
    )
    parts.update(overrides)
    return ConversionPipeline(**parts)


def test_verified_on_first_try():
    result = make_pipeline(converter=FakeConverter("GOOD")).convert(
        "python", "javascript", "print(1)"
    )
    assert result.status == "verified"
    assert result.attempts == 0
    assert result.code == "GOOD"
    assert result.report.all_passed


def test_debug_loop_fixes_conversion():
    debugger = FakeDebugger()
    result = make_pipeline(debugger=debugger).convert("python", "java", "print(1)")
    assert result.status == "verified"
    assert result.code == "GOOD"
    assert result.attempts == 1 and debugger.calls == 1


def test_gives_up_after_max_retries():
    result = make_pipeline(debugger=FakeDebugger(fixes=False)).convert(
        "python", "c", "print(1)"
    )
    assert result.status == "failed"
    assert result.attempts == settings.max_debug_retries


def test_same_language_is_rejected():
    converter = FakeConverter()
    result = make_pipeline(converter=converter).convert("python", "py", "print(1)")
    assert result.status == "invalid"
    assert converter.calls == 0


def test_unsupported_target_language():
    result = make_pipeline().convert("python", "cobol", "print(1)")
    assert result.status == "invalid"
    assert "cobol" in result.message.lower()


def test_empty_code_is_rejected():
    assert make_pipeline().convert("python", "java", "   ").status == "invalid"


def test_sandbox_down_stops_early():
    converter = FakeConverter()
    pipeline = make_pipeline(
        converter=converter, sandbox_check=lambda: (False, "Docker is down")
    )
    result = pipeline.convert("python", "java", "print(1)")
    assert result.status == "error"
    assert result.message == "Docker is down"
    assert converter.calls == 0


def test_unrunnable_source_gives_unverified():
    converter = FakeConverter("GOOD")
    result = make_pipeline(converter=converter, runner=failing_runner).convert(
        "python", "java", "print(1)"
    )
    assert result.status == "unverified"
    assert converter.calls == 1
    assert "NOT verified" in result.message


def test_input_suite_cleans_inputs():
    suite = InputSuite.model_validate({"inputs": [5, "5", "3 4", None]})
    assert suite.inputs == ["5\n", "3 4\n", ""]


def test_input_suite_allows_empty_input_but_not_empty_list():
    assert InputSuite.model_validate({"inputs": [""]}).inputs == [""]
    with pytest.raises(ValueError):
        InputSuite.model_validate({"inputs": []})


def test_events_reach_the_callback():
    seen: list[str] = []
    make_pipeline(converter=FakeConverter("GOOD")).convert(
        "python", "java", "print(1)", on_event=seen.append
    )
    assert any("Tests" in event for event in seen)
    


def test_trap_inputs_are_always_tried():
    seen: list[str] = []

    def recording_runner(language, code, stdin="", timeout=None):
        seen.append(stdin)
        return ExecutionResult(stdout="out\n", exit_code=0)

    make_pipeline(
        converter=FakeConverter("GOOD"), runner=recording_runner
    ).convert("python", "java", "print(1)")
    assert "\n" in seen and "-7 2\n" in seen


class UnchangedThenFixedDebugger:
    def __init__(self):
        self.calls = 0

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.calls += 1
        if self.calls == 1:
            return DebugResult(
                diagnosis="not sure", code=code, changed=False, test_suspect=False
            )
        return DebugResult(
            diagnosis="fixed it", code="GOOD", changed=True, test_suspect=False
        )


def test_unchanged_answer_is_retried_instead_of_giving_up():
    debugger = UnchangedThenFixedDebugger()
    result = make_pipeline(debugger=debugger).convert("python", "java", "print(1)")
    assert result.status == "verified"
    assert debugger.calls == 2
    
    


class GradedTester:
    """GOOD passes everything, OK passes one test, anything else passes none."""

    def run(self, language, code, scenarios, timeout=None):
        if code == "GOOD":
            passed = len(scenarios)
        elif code == "OK":
            passed = 1
        else:
            passed = 0
        results = [
            ScenarioResult(scenario=s, passed=i < passed) for i, s in enumerate(scenarios)
        ]
        return ScenarioReport(results=results)


class ScriptedDebugger:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = 0
        self.seen_code: list[str] = []

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.seen_code.append(code)
        new_code = self.codes[min(self.calls, len(self.codes) - 1)]
        self.calls += 1
        return DebugResult(diagnosis="step", code=new_code, changed=True, test_suspect=False)


def test_worse_fix_goes_back_to_best_version():
    debugger = ScriptedDebugger(["WORSE", "GOOD"])
    result = make_pipeline(
        converter=FakeConverter("OK"), tester=GradedTester(), debugger=debugger
    ).convert("python", "java", "print(1)")
    assert result.status == "verified"
    assert debugger.seen_code[1] == "OK"  # the second attempt started from the best version


def test_failed_result_returns_the_best_version():
    result = make_pipeline(
        converter=FakeConverter("OK"),
        tester=GradedTester(),
        debugger=ScriptedDebugger(["WORSE"]),
    ).convert("python", "java", "print(1)")
    assert result.status == "failed"
    assert result.code == "OK"


class RaisingDesigner:
    def run(self, language, code, count=6):
        raise AgentError("designer failed")


def test_designer_failure_falls_back_to_trap_inputs():
    result = make_pipeline(
        designer=RaisingDesigner(), converter=FakeConverter("GOOD")
    ).convert("python", "java", "print(1)")
    assert result.status == "verified"
    


def float_runner(language, code, stdin="", timeout=None):
    return ExecutionResult(stdout="4.0\n", exit_code=0)


class DotZeroTester:
    """The converted program prints 4 where the original printed 4.0, until its code is GOOD."""

    def run(self, language, code, scenarios, timeout=None):
        ok = code == "GOOD"
        return ScenarioReport(
            results=[
                ScenarioResult(
                    scenario=s,
                    passed=ok,
                    actual_output=s.expected_output if ok else "4\n",
                )
                for s in scenarios
            ]
        )


class RecordingDebugger:
    def __init__(self):
        self.failures_seen = []

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.failures_seen.append(failures_text)
        return DebugResult(diagnosis="x", code="GOOD", changed=True, test_suspect=False)


def test_debugger_receives_the_formatting_analysis():
    debugger = RecordingDebugger()
    result = make_pipeline(
        tester=DotZeroTester(), debugger=debugger, runner=float_runner
    ).convert("python", "javascript", "print(1.5 + 2.5)")
    assert result.status == "verified"
    assert "do NOT change the arithmetic" in debugger.failures_seen[0]
    


def two_input_runner(language, code, stdin="", timeout=None):
    """Only two inputs give a usable reference output; every other input makes the original crash."""
    if stdin in ("-7 2\n", "7 -2\n"):
        return ExecutionResult(stdout="out\n", exit_code=0)
    return ExecutionResult(stderr="crash", exit_code=1)


def test_few_comparable_inputs_are_not_called_verified():
    result = make_pipeline(
        converter=FakeConverter("GOOD"), runner=two_input_runner
    ).convert("python", "java", "print(1)")
    assert result.status == "unverified"
    assert "too few" in result.message


def test_float_and_two_number_inputs_are_always_tried():
    seen: list[str] = []

    def recording_runner(language, code, stdin="", timeout=None):
        seen.append(stdin)
        return ExecutionResult(stdout="out\n", exit_code=0)

    make_pipeline(converter=FakeConverter("GOOD"), runner=recording_runner).convert(
        "python", "java", "print(1)"
    )
    assert "1.5 2.5\n" in seen and "3 5\n" in seen