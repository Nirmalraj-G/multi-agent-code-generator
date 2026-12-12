import pytest

from src.agents.base_agent import AgentError
from src.agents.expectation_checker import Verdict
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import Scenario, ScenarioReport, ScenarioResult
from src.workflow.arbitration import arbitrate

REQS = Requirements(status="clear", task_summary="t", input_format="i", output_format="o")


def failing(name, expected, actual, **extra):
    scenario = Scenario(name=name, input="1", expected_output=expected)
    return ScenarioResult(scenario=scenario, passed=False, actual_output=actual, **extra)


def passing(name, expected, actual):
    scenario = Scenario(name=name, input="1", expected_output=expected)
    return ScenarioResult(scenario=scenario, passed=True, actual_output=actual)


class FixedChecker:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    def expected_output(self, requirements, input_text):
        answer = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        return answer


class RaisingChecker:
    def expected_output(self, requirements, input_text):
        raise AgentError("down")


def run_arbitration(results, checker, **kwargs):
    scenarios = [r.scenario for r in results]
    outcome = arbitrate(ScenarioReport(results=results), scenarios, REQS, checker, **kwargs)
    return outcome, scenarios


def test_wrong_test_is_corrected_when_the_checker_agrees_with_the_code():
    outcome, _ = run_arbitration([failing("zero", "Odd", "Even")], FixedChecker(["Even"]))
    assert outcome.scenarios[0].expected_output == "Even"
    assert len(outcome.corrected) == 1 and "zero" in outcome.corrected[0]


def test_test_is_kept_when_the_checker_agrees_with_the_test():
    outcome, _ = run_arbitration([failing("seven", "Odd", "Even")], FixedChecker(["Odd"]))
    assert outcome.corrected == []
    assert outcome.scenarios[0].expected_output == "Odd"


def test_test_is_kept_when_the_checker_agrees_with_neither():
    outcome, _ = run_arbitration([failing("x", "Odd", "Even")], FixedChecker(["Neither"]))
    assert outcome.corrected == []


def test_passing_tests_are_not_checked():
    checker = FixedChecker(["x"])
    run_arbitration([passing("a", "Even", "Even")], checker)
    assert checker.calls == 0


def test_crashes_timeouts_and_sandbox_errors_are_not_checked():
    checker = FixedChecker(["x"])
    run_arbitration(
        [
            failing("crash", "Even", "", exit_code=1, stderr="boom"),
            failing("slow", "Even", "", timed_out=True),
            failing("env", "Even", "", error="sandbox_unavailable"),
        ],
        checker,
    )
    assert checker.calls == 0


def test_number_of_checks_is_limited():
    checker = FixedChecker(["Zzz"])
    results = [failing(f"t{i}", "Odd", "Even") for i in range(5)]
    run_arbitration(results, checker, max_checks=3)
    assert checker.calls == 3


def test_checker_failure_keeps_the_tests():
    outcome, scenarios = run_arbitration([failing("a", "Odd", "Even")], RaisingChecker())
    assert outcome.skipped == "down"
    assert outcome.corrected == []
    assert outcome.scenarios == scenarios


def test_original_scenarios_are_not_modified():
    outcome, scenarios = run_arbitration([failing("a", "Odd", "Even")], FixedChecker(["Even"]))
    assert scenarios[0].expected_output == "Odd"
    assert outcome.scenarios[0].expected_output == "Even"


def test_verdict_accepts_numbers_and_requires_an_output():
    assert Verdict.model_validate({"correct_output": 5}).correct_output == "5"
    with pytest.raises(ValueError):
        Verdict.model_validate({"reasoning": "no answer given"})