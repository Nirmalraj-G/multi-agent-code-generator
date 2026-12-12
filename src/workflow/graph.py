"""The LangGraph workflow that connects all six agents."""

import functools
from collections.abc import Iterator

from langgraph.graph import END, START, StateGraph

from src.agents.base_agent import AgentError
from src.agents.code_generator import CodeGenerator
from src.agents.code_reviewer import CodeReviewer
from src.agents.debugging_agent import DebuggingAgent
from src.agents.expectation_checker import ExpectationChecker
from src.agents.explanation_agent import ExplanationAgent
from src.agents.requirement_analyzer import RequirementAnalyzer
from src.agents.testing_agent import TestingAgent
from src.config import settings
from src.llm.client import LLMError
from src.sandbox.executor import check_sandbox
from src.sandbox.languages import UnsupportedLanguageError
from src.utils.logger import get_logger
from src.workflow.arbitration import arbitrate
from src.workflow.state import (
    STATUS_CLARIFY,
    STATUS_ERROR,
    STATUS_FAILED,
    STATUS_INVALID,
    STATUS_PASSED,
    STATUS_UNVERIFIED,
    WorkflowState,
)

log = get_logger("workflow")

# Safety net: the graph can never loop forever
CONFIG = {"recursion_limit": 40}


# ------------------------------------------------------------------
# Error handling: a failing node ends the run cleanly, it never crashes the app
# ------------------------------------------------------------------
def safe_node(fn):
    @functools.wraps(fn)
    def wrapper(state: WorkflowState) -> dict:
        try:
            return fn(state)
        except (AgentError, LLMError, UnsupportedLanguageError) as exc:
            log.warning("node '%s' failed: %s", fn.__name__, exc)
            return {
                "status": STATUS_ERROR,
                "message": str(exc),
                "events": [f"Error in {fn.__name__}: {exc}"],
            }
        except Exception as exc:  # an unexpected bug: report it, do not crash
            log.exception("unexpected error in node '%s'", fn.__name__)
            return {
                "status": STATUS_ERROR,
                "message": f"Unexpected error: {exc}",
                "events": [f"Unexpected error in {fn.__name__}: {exc}"],
            }

    return wrapper


# ------------------------------------------------------------------
# Routers (the conditional edges). Pure functions, so they are easy to test.
# ------------------------------------------------------------------
def ok_or_stop(state: WorkflowState) -> str:
    """Continue unless a node has already set a final status."""
    return "stop" if state.get("status") else "continue"


def route_after_tests(state: WorkflowState) -> str:
    if state.get("status"):
        return "stop"
    report = state["report"]
    if report.all_passed:
        return "explain"
    if report.has_sandbox_problem:  # Docker is down: debugging cannot help
        return "fail"
    if state.get("debug_attempts", 0) >= settings.max_debug_retries:
        return "fail"
    if not state.get("tests_checked"):
        return "check"  # first make sure the failing tests are not the problem
    return "debug"


def route_after_debug(state: WorkflowState) -> str:
    if state.get("status"):
        return "stop"
    if state.get("stop_reason"):
        return "fail"
    return "retest"


def merge_update(state: dict, update: dict | None) -> dict:
    """Apply one node's update to a copy of the state (events are appended)."""
    merged = dict(state)
    for key, value in (update or {}).items():
        if key == "events":
            merged["events"] = list(merged.get("events", [])) + list(value)
        else:
            merged[key] = value
    return merged


class Pipeline:
    """Holds the six agents and the compiled graph. Agents can be swapped for fakes in tests."""

    def __init__(
        self,
        analyzer=None,
        generator=None,
        reviewer=None,
        tester=None,
        debugger=None,
        explainer=None,
        sandbox_check=None,
        checker=None,
    ) -> None:
        self.analyzer = analyzer or RequirementAnalyzer()
        self.generator = generator or CodeGenerator()
        self.reviewer = reviewer or CodeReviewer()
        self.tester = tester or TestingAgent()
        self.debugger = debugger or DebuggingAgent()
        self.explainer = explainer or ExplanationAgent()
        self.sandbox_check = sandbox_check or check_sandbox
        self.checker = checker or ExpectationChecker()
        self.graph = self._build()

    # ---------------------------- nodes ----------------------------
    def analyze(self, state: WorkflowState) -> dict:
        reqs = self.analyzer.run(state["request"], state["language"])
        if reqs.status == "needs_clarification":
            return {
                "requirements": reqs,
                "status": STATUS_CLARIFY,
                "message": reqs.clarifying_question or "Could you describe the task in more detail?",
                "events": ["The request is not specific enough; asking the user for details"],
            }
        if reqs.status == "invalid":
            return {
                "requirements": reqs,
                "status": STATUS_INVALID,
                "message": reqs.reason or "This does not look like a programming request.",
                "events": [f"Request rejected: {reqs.reason}"],
            }
        return {
            "requirements": reqs,
            "events": [f"Request understood: {reqs.task_summary}"],
        }
        
    def check_docker(self, state: WorkflowState) -> dict:
        """Fail fast: stop before any code is generated if the sandbox cannot run it."""
        ok, message = self.sandbox_check()
        if ok:
            return {"events": ["Sandbox is ready"]}
        return {
            "status": STATUS_ERROR,
            "message": message,
            "events": ["Sandbox unavailable; stopping before any code is generated"],
        }

    def write_tests(self, state: WorkflowState) -> dict:
        scenarios = self.tester.generate(state["requirements"])
        return {
            "scenarios": scenarios,
            "events": [f"Created {len(scenarios)} test case(s) from the specification"],
        }

    def generate(self, state: WorkflowState) -> dict:
        code = self.generator.run(
            state["language"],
            state["requirements"],
            previous_code=state.get("previous_code"),
            change_request=state.get("change_request"),
        )
        return {"code": code, "events": [f"Code generated ({len(code.splitlines())} lines)"]}

    def review(self, state: WorkflowState) -> dict:
        review = self.reviewer.run(state["language"], state["requirements"], state["code"])
        count = len(review.issues)
        note = "no issues" if count == 0 else f"{count} issue(s)"
        return {
            "review": review,
            "events": [f"Code review: {note} (advice only; the tests decide)"],
        }

    def run_tests(self, state: WorkflowState) -> dict:
        report = self.tester.run(state["language"], state["code"], state["scenarios"])
        update: dict = {
            "report": report,
            "events": [f"Tests: {report.passed_count}/{report.total} passed"],
        }
        best = state.get("best_report")
        if best is None or report.passed_count > best.passed_count:
            update["best_code"] = state["code"]
            update["best_report"] = report
        elif report.passed_count < best.passed_count and not report.has_sandbox_problem:
            # the last fix made things worse: go back to the best version so far
            update["code"] = state["best_code"]
            update["report"] = best
            update["attempt_notes"] = state.get("attempt_notes", []) + ["That attempt made MORE tests fail than before. Do not repeat that idea."]
            update["events"].append("That change made things worse; going back to the best version so far")
        return update
    
    def check_tests(self, state: WorkflowState) -> dict:
        """Before debugging: make sure the failing tests themselves are not wrong."""
        arbitration = arbitrate(state["report"], state["scenarios"], state["requirements"], self.checker)
        update: dict = {"tests_checked": True, "events": []}
        if arbitration.skipped:
            update["events"].append(f"Could not double-check the failing tests: {arbitration.skipped}")
        if not arbitration.corrected:
            return update

        report = self.tester.run(state["language"], state["code"], arbitration.scenarios)
        update["scenarios"] = arbitration.scenarios
        update["report"] = report
        update["best_code"] = state["code"]
        update["best_report"] = report
        update["events"] += [f"Test check: {note}" for note in arbitration.corrected]
        update["events"].append(f"Tests after the correction: {report.passed_count}/{report.total} passed")
        return update

    def debug(self, state: WorkflowState) -> dict:
        attempt = state.get("debug_attempts", 0) + 1
        notes = state.get("attempt_notes", [])
        review = state.get("review")
        review_text = review.issues_as_text() if review and review.issues else ""

        result = self.debugger.run(
            state["language"],
            state["requirements"],
            state["code"],
            state["report"].failures_as_text(),
            review_notes=review_text,
            previous_attempts=notes,
        )
        update: dict = {
            "debug_attempts": attempt,
            "attempt_notes": notes + [result.diagnosis],
            "events": [f"Debug attempt {attempt}: {result.diagnosis}"],
        }
        if result.test_suspect:
            update["stop_reason"] = "test_suspect"
        elif not result.changed:
            update["stop_reason"] = "no_change"
        else:
            update["code"] = result.code
        return update

    def explain(self, state: WorkflowState) -> dict:
        report = state["report"]
        attempts = state.get("debug_attempts", 0)
        when = f"after {attempts} debugging attempt(s)" if attempts else "on the first run"
        update: dict = {
            "status": STATUS_PASSED,
            "message": f"All {report.total} tests passed {when}.",
        }
        try:
            update["explanation"] = self.explainer.run(
                state["language"], state["code"], state["requirements"].task_summary
            )
            update["events"] = ["Explanation ready"]
        except (AgentError, LLMError) as exc:
            # the code works, so a missing explanation must not turn this into a failure
            update["events"] = [f"Explanation unavailable: {exc}"]
        return update

    def finish_failed(self, state: WorkflowState) -> dict:
        report = state["report"]
        attempts = state.get("debug_attempts", 0)

        if report.has_sandbox_problem:
            return {
                "status": STATUS_ERROR,
                "message": "The code sandbox is not available. Please make sure Docker Desktop is running (and not paused), then try again.",
                "events": ["Sandbox unavailable; stopping"],
            }
        if state.get("stop_reason") == "test_suspect":
            return {
                "status": STATUS_UNVERIFIED,
                "message": (
                    "The debugging agent believes the code follows your request and that some "
                    f"test expectations may be wrong ({report.passed_count}/{report.total} tests pass). "
                    "Please check the failing tests."
                ),
                "events": ["Stopped: the failing tests may themselves be wrong"],
            }
        return {
            "status": STATUS_FAILED,
            "message": (
                f"Could not make all tests pass after {attempts} debugging attempt(s) "
                f"({report.passed_count}/{report.total} passing). The best version is shown below."
            ),
            "events": ["Stopped: giving up on this solution"],
        }

    # ---------------------------- graph ----------------------------
    def _build(self):
        g = StateGraph(WorkflowState)

        g.add_node("analyze", safe_node(self.analyze))
        g.add_node("check_sandbox", safe_node(self.check_docker))
        g.add_node("write_tests", safe_node(self.write_tests))
        g.add_node("generate", safe_node(self.generate))
        g.add_node("review", safe_node(self.review))
        g.add_node("run_tests", safe_node(self.run_tests))
        g.add_node("debug", safe_node(self.debug))
        g.add_node("check_tests", safe_node(self.check_tests))
        g.add_node("explain", safe_node(self.explain))
        g.add_node("finish_failed", safe_node(self.finish_failed))

        g.add_edge(START, "analyze")
        g.add_conditional_edges("analyze", ok_or_stop, {"continue": "check_sandbox", "stop": END})
        g.add_conditional_edges("check_sandbox", ok_or_stop, {"continue": "write_tests", "stop": END})
        g.add_conditional_edges("write_tests", ok_or_stop, {"continue": "generate", "stop": END})
        g.add_conditional_edges("generate", ok_or_stop, {"continue": "review", "stop": END})
        g.add_conditional_edges("review", ok_or_stop, {"continue": "run_tests", "stop": END})
        g.add_conditional_edges("run_tests", route_after_tests, {"explain": "explain","check": "check_tests","debug": "debug","fail": "finish_failed","stop": END,},)
        g.add_conditional_edges("check_tests",route_after_tests,{"explain": "explain", "debug": "debug", "fail": "finish_failed", "stop": END},)
        g.add_conditional_edges("debug", route_after_debug, {"retest": "run_tests", "fail": "finish_failed", "stop": END},)
        g.add_edge("explain", END)
        g.add_edge("finish_failed", END)
        return g.compile()

    # ---------------------------- public API ----------------------------
    @staticmethod
    def _initial_state(request, language, previous_code, change_request) -> WorkflowState:
        state: WorkflowState = {
            "request": request,
            "language": language,
            "debug_attempts": 0,
            "attempt_notes": [],
            "events": [],
        }
        if previous_code:
            state["previous_code"] = previous_code
        if change_request:
            state["change_request"] = change_request
        return state

    def run(
        self,
        request: str,
        language: str,
        previous_code: str | None = None,
        change_request: str | None = None,
    ) -> WorkflowState:
        """Run the whole workflow and return the final state."""
        state = self._initial_state(request, language, previous_code, change_request)
        return self.graph.invoke(state, config=CONFIG)

    def stream(
        self,
        request: str,
        language: str,
        previous_code: str | None = None,
        change_request: str | None = None,
    ) -> Iterator[tuple[str, dict, dict]]:
        """Yield (node_name, update, state_so_far) after every step (used by the UI)."""
        state = self._initial_state(request, language, previous_code, change_request)
        shown: dict = dict(state)
        for chunk in self.graph.stream(state, config=CONFIG, stream_mode="updates"):
            for node, update in chunk.items():
                shown = merge_update(shown, update)
                yield node, (update or {}), shown


_default_pipeline: Pipeline | None = None


def get_pipeline() -> Pipeline:
    global _default_pipeline
    if _default_pipeline is None:
        _default_pipeline = Pipeline()
    return _default_pipeline


def run_pipeline(request: str, language: str, **kwargs) -> WorkflowState:
    return get_pipeline().run(request, language, **kwargs)