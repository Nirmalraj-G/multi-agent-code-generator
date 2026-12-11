from src.agents.base_agent import AgentError
from src.agents.code_reviewer import ReviewResult
from src.agents.debugging_agent import DebugResult
from src.agents.explanation_agent import ExplanationResult
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import Scenario, ScenarioReport, ScenarioResult
from src.config import settings
from src.workflow.graph import Pipeline, ok_or_stop, route_after_debug, route_after_tests

CLEAR = Requirements(
    status="clear", task_summary="demo task", input_format="n", output_format="Yes or No"
)
SCENARIOS = [
    Scenario(name="a", input="1", expected_output="x"),
    Scenario(name="b", input="2", expected_output="y"),
]


def make_report(passed: list[bool], error: str | None = None) -> ScenarioReport:
    results = [
        ScenarioResult(scenario=SCENARIOS[i % 2], passed=ok, error=error)
        for i, ok in enumerate(passed)
    ]
    return ScenarioReport(results=results)


# ---------------- fake agents ----------------
class FakeAnalyzer:
    def __init__(self, reqs=CLEAR):
        self.reqs = reqs

    def run(self, request, language):
        return self.reqs


class FakeTester:
    def __init__(self, sandbox_error=False):
        self.sandbox_error = sandbox_error

    def generate(self, requirements, count=6):
        return SCENARIOS

    def run(self, language, code, scenarios, timeout=None):
        if self.sandbox_error:
            return make_report([False, False], error="sandbox_unavailable")
        ok = "FIXED" in code  # the fake "program" works only once it contains FIXED
        return make_report([ok, ok])


class FakeGenerator:
    def __init__(self, code="BUGGY"):
        self.code = code
        self.calls = 0

    def run(self, language, requirements, previous_code=None, change_request=None):
        self.calls += 1
        return self.code


class RaisingGenerator:
    def run(self, language, requirements, previous_code=None, change_request=None):
        raise AgentError("boom")


class FakeReviewer:
    def run(self, language, requirements, code):
        return ReviewResult()


class FakeDebugger:
    def __init__(self, fixes=True):
        self.fixes = fixes
        self.calls = 0

    def run(self, language, requirements, code, failures_text,
            review_notes="", previous_attempts=None):
        self.calls += 1
        new_code = "FIXED" if self.fixes else f"STILL BUGGY {self.calls}"
        return DebugResult(
            diagnosis="changed something", code=new_code, changed=True, test_suspect=False
        )


class FakeExplainer:
    def run(self, language, code, task_summary=""):
        return ExplanationResult(overview="ok")


def make_pipeline(**overrides) -> Pipeline:
    parts = dict(
        analyzer=FakeAnalyzer(),
        tester=FakeTester(),
        generator=FakeGenerator(),
        reviewer=FakeReviewer(),
        debugger=FakeDebugger(),
        explainer=FakeExplainer(),
        sandbox_check=lambda: (True, ""),
    )
    parts.update(overrides)
    return Pipeline(**parts)


# ---------------- router tests ----------------
def test_ok_or_stop():
    assert ok_or_stop({}) == "continue"
    assert ok_or_stop({"status": "error"}) == "stop"


def test_route_after_tests_all_passed():
    assert route_after_tests({"report": make_report([True, True])}) == "explain"


def test_route_after_tests_failures_go_to_debug():
    state = {"report": make_report([True, False]), "debug_attempts": 0}
    assert route_after_tests(state) == "debug"


def test_route_after_tests_gives_up_after_max_retries():
    state = {
        "report": make_report([False, False]),
        "debug_attempts": settings.max_debug_retries,
    }
    assert route_after_tests(state) == "fail"


def test_route_after_tests_sandbox_problem():
    state = {"report": make_report([False], error="sandbox_unavailable"), "debug_attempts": 0}
    assert route_after_tests(state) == "fail"


def test_route_after_tests_stops_on_error_status():
    assert route_after_tests({"status": "error"}) == "stop"


def test_route_after_debug_retests():
    assert route_after_debug({}) == "retest"


def test_route_after_debug_fails_when_agent_stopped():
    assert route_after_debug({"stop_reason": "no_change"}) == "fail"


def test_graph_has_all_nodes():
    nodes = set(make_pipeline().graph.get_graph().nodes)
    expected = {"analyze", "write_tests", "generate", "review",
                "run_tests", "debug", "explain", "finish_failed"}
    assert expected <= nodes


# ---------------- full-workflow tests with fake agents ----------------
def test_pass_on_first_try():
    final = make_pipeline(generator=FakeGenerator("FIXED")).run("do it", "python")
    assert final["status"] == "passed"
    assert final["debug_attempts"] == 0
    assert final["explanation"].overview == "ok"


def test_debug_loop_fixes_the_code():
    debugger = FakeDebugger()
    final = make_pipeline(debugger=debugger).run("do it", "python")
    assert final["status"] == "passed"
    assert final["code"] == "FIXED"
    assert final["debug_attempts"] == 1
    assert debugger.calls == 1


def test_gives_up_after_max_retries():
    final = make_pipeline(debugger=FakeDebugger(fixes=False)).run("do it", "python")
    assert final["status"] == "failed"
    assert final["debug_attempts"] == settings.max_debug_retries


def test_ambiguous_request_stops_early():
    generator = FakeGenerator()
    reqs = Requirements(status="needs_clarification", clarifying_question="Which task?")
    final = make_pipeline(analyzer=FakeAnalyzer(reqs), generator=generator).run("hmm", "python")
    assert final["status"] == "needs_clarification"
    assert final["message"] == "Which task?"
    assert generator.calls == 0


def test_invalid_request_stops_early():
    reqs = Requirements(status="invalid", reason="Not a programming task")
    final = make_pipeline(analyzer=FakeAnalyzer(reqs)).run("capital of France?", "python")
    assert final["status"] == "invalid"
    assert "Not a programming task" in final["message"]


def test_sandbox_down_does_not_trigger_debugging():
    debugger = FakeDebugger()
    final = make_pipeline(tester=FakeTester(sandbox_error=True), debugger=debugger).run(
        "do it", "python"
    )
    assert final["status"] == "error"
    assert "Docker" in final["message"]
    assert debugger.calls == 0


def test_agent_exception_becomes_error_status():
    final = make_pipeline(generator=RaisingGenerator()).run("do it", "python")
    assert final["status"] == "error"
    assert final["message"] == "boom"


def test_stream_reports_nodes_in_order():
    pipeline = make_pipeline(generator=FakeGenerator("FIXED"))
    nodes = [node for node, _, _ in pipeline.stream("do it", "python")]
    assert nodes == ["analyze", "check_sandbox", "write_tests", "generate", "review", "run_tests", "explain"]
    


def test_sandbox_preflight_failure_stops_before_generating():
    generator = FakeGenerator()
    pipeline = make_pipeline(
        generator=generator, sandbox_check=lambda: (False, "Docker is down")
    )
    final = pipeline.run("do it", "python")
    assert final["status"] == "error"
    assert final["message"] == "Docker is down"
    assert generator.calls == 0