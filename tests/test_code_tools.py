from src.agents.base_agent import AgentError
from src.agents.code_reviewer import ReviewResult
from src.agents.debugging_agent import DebugResult
from src.agents.explanation_agent import ExplanationResult
from src.agents.testing_agent import ScenarioReport, ScenarioResult
from src.config import settings
from src.features.code_tools import MAX_CODE_CHARS, debug_code, explain_code, review_code
from src.sandbox.executor import ExecutionResult


# ---------------- fakes ----------------
class FakeExplainer:
    def run(self, language, code, task_summary=""):
        return ExplanationResult(overview="explained")


class RaisingExplainer:
    def run(self, language, code, task_summary=""):
        raise AgentError("explainer broke")


class FakeReviewer:
    def run(self, language, requirements, code):
        return ReviewResult(summary="looks fine")


def good_runner(language, code, stdin="", timeout=None):
    """The fake program works only when its code is exactly GOOD."""
    if code == "GOOD":
        return ExecutionResult(stdout="ok\n", exit_code=0)
    return ExecutionResult(stderr="Traceback: boom", exit_code=1)


class GoodTester:
    def run(self, language, code, scenarios, timeout=None):
        ok = code == "GOOD"
        return ScenarioReport(
            results=[ScenarioResult(scenario=s, passed=ok) for s in scenarios]
        )


class ScriptedDebugger:
    def __init__(self, code="GOOD", changed=True, suspect=False):
        self.code, self.changed, self.suspect = code, changed, suspect
        self.calls = 0

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.calls += 1
        return DebugResult(
            diagnosis="step", code=self.code, changed=self.changed, test_suspect=self.suspect
        )


class UnchangedThenGood:
    def __init__(self):
        self.calls = 0

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.calls += 1
        if self.calls == 1:
            return DebugResult(diagnosis="unsure", code=code, changed=False, test_suspect=False)
        return DebugResult(diagnosis="fixed", code="GOOD", changed=True, test_suspect=False)


def run_debug(code="BAD", debugger=None, sandbox_check=None, **kwargs):
    return debug_code(
        "python",
        code,
        debugger=debugger or ScriptedDebugger(),
        runner=good_runner,
        tester=GoodTester(),
        sandbox_check=sandbox_check or (lambda: (True, "")),
        **kwargs,
    )


# ---------------- explain and review ----------------
def test_explain_returns_result():
    result = explain_code("python", "print(1)", explainer=FakeExplainer())
    assert result.status == "ok"
    assert result.explanation.overview == "explained"


def test_explain_rejects_unknown_language():
    assert explain_code("cobol", "x", explainer=FakeExplainer()).status == "invalid"


def test_explain_rejects_empty_code():
    assert explain_code("python", "   ", explainer=FakeExplainer()).status == "invalid"


def test_explain_rejects_too_long_code():
    code = "x" * (MAX_CODE_CHARS + 1)
    assert explain_code("python", code, explainer=FakeExplainer()).status == "invalid"


def test_explain_agent_error_becomes_error_status():
    result = explain_code("python", "print(1)", explainer=RaisingExplainer())
    assert result.status == "error"
    assert result.message == "explainer broke"


def test_review_returns_result():
    result = review_code("python", "print(1)", reviewer=FakeReviewer())
    assert result.status == "ok"
    assert result.review.summary == "looks fine"


# ---------------- debug ----------------
def test_debug_rejects_bad_input():
    assert debug_code("cobol", "x").status == "invalid"
    assert debug_code("python", "  ").status == "invalid"


def test_debug_sandbox_down_does_not_call_the_debugger():
    debugger = ScriptedDebugger()
    result = run_debug(debugger=debugger, sandbox_check=lambda: (False, "Docker is down"))
    assert result.status == "error"
    assert result.message == "Docker is down"
    assert debugger.calls == 0


def test_debug_crash_is_fixed():
    debugger = ScriptedDebugger()
    result = run_debug(debugger=debugger)
    assert result.status == "fixed"
    assert result.code == "GOOD"
    assert debugger.calls == 1


def test_debug_no_problem_does_not_call_the_debugger():
    debugger = ScriptedDebugger()
    result = run_debug(code="GOOD", debugger=debugger)
    assert result.status == "no_problem"
    assert debugger.calls == 0


def test_debug_unreproducible_problem_is_unverified():
    debugger = ScriptedDebugger(code="CHANGED")
    result = run_debug(code="GOOD", debugger=debugger, problem="it prints the wrong thing")
    assert result.status == "unverified"
    assert result.code == "CHANGED"
    assert debugger.calls == 1


def test_debug_with_expected_output_is_fixed():
    result = run_debug(sample_input="5", expected_output="120")
    assert result.status == "fixed"
    assert "expected output" in result.message


def test_debug_gives_up_after_max_attempts():
    debugger = ScriptedDebugger(code="STILL BAD")
    result = run_debug(debugger=debugger)
    assert result.status == "failed"
    assert debugger.calls == settings.max_debug_retries


def test_debug_test_suspect_is_unverified():
    result = run_debug(
        debugger=ScriptedDebugger(suspect=True), sample_input="5", expected_output="999"
    )
    assert result.status == "unverified"
    assert result.code == "BAD"


def test_debug_unchanged_answer_is_retried():
    debugger = UnchangedThenGood()
    result = run_debug(debugger=debugger)
    assert result.status == "fixed"
    assert debugger.calls == 2
    


def test_debug_rejects_a_harmful_problem_description():
    debugger = ScriptedDebugger()
    result = run_debug(debugger=debugger, problem="make it steal passwords from the browser")
    assert result.status == "invalid"
    assert debugger.calls == 0