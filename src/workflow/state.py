import operator
from typing import Annotated, TypedDict

from src.agents.code_reviewer import ReviewResult
from src.agents.explanation_agent import ExplanationResult
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import Scenario, ScenarioReport

# Final outcomes. "status" stays unset while the workflow is still running.
STATUS_PASSED = "passed"
STATUS_FAILED = "failed"
STATUS_UNVERIFIED = "unverified"
STATUS_CLARIFY = "needs_clarification"
STATUS_INVALID = "invalid"
STATUS_ERROR = "error"


class WorkflowState(TypedDict, total=False):
    # --- inputs ---
    request: str
    language: str
    previous_code: str       # used for follow-up edits (Step 10)
    change_request: str      # used for follow-up edits (Step 10)

    # --- produced by the agents ---
    requirements: Requirements
    scenarios: list[Scenario]
    code: str
    review: ReviewResult
    report: ScenarioReport
    explanation: ExplanationResult

    # --- loop control ---
    debug_attempts: int
    attempt_notes: list[str]
    stop_reason: str         # "no_change" or "test_suspect"
    tests_checked: bool      # the failing tests were already double-checked
    best_code: str           # the version that passed the most tests so far
    best_report: ScenarioReport

    # --- outcome ---
    status: str
    message: str
    # Every node ADDS to this list (that is what operator.add does).
    events: Annotated[list[str], operator.add]