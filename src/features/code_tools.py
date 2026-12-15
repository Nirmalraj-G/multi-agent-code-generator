"""Tools for code the user pastes in: explain, review and debug."""

from collections.abc import Callable
from dataclasses import dataclass, field

from src.utils.validators import check_harmful
from src.agents.base_agent import AgentError
from src.agents.code_reviewer import CodeReviewer, ReviewResult
from src.agents.debugging_agent import DebuggingAgent
from src.agents.explanation_agent import ExplanationAgent, ExplanationResult
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import SANDBOX_PROBLEMS, Scenario, TestingAgent
from src.config import settings
from src.llm.client import LLMError
from src.sandbox.executor import check_sandbox, run_code
from src.sandbox.languages import UnsupportedLanguageError, get_language
from src.utils.logger import get_logger

log = get_logger("code_tools")

MAX_CODE_CHARS = 20_000
NOT_STATED = "Not stated; work it out from the code."
SANDBOX_STOPPED = (
    "The code sandbox is not available. Please make sure Docker Desktop is running "
    "(and not paused), then try again."
)


def _check_input(language: str, code: str) -> tuple[str | None, str | None]:
    """Return (normalised language name, error message). One of the two is None."""
    try:
        spec = get_language(language)
    except UnsupportedLanguageError as exc:
        return None, str(exc)
    if not (code or "").strip():
        return None, "No code was provided."
    if len(code) > MAX_CODE_CHARS:
        return None, f"The code is too long (limit {MAX_CODE_CHARS} characters)."
    return spec.name, None


# ----------------------------------------------------------------------
# Explain and review
# ----------------------------------------------------------------------
@dataclass
class ToolResult:
    status: str  # ok | invalid | error
    message: str = ""
    explanation: ExplanationResult | None = None
    review: ReviewResult | None = None


def explain_code(language: str, code: str, description: str = "", explainer=None) -> ToolResult:
    """Step-by-step explanation, estimated complexity and optimization ideas."""
    name, error = _check_input(language, code)
    if error:
        return ToolResult("invalid", error)
    try:
        explanation = (explainer or ExplanationAgent()).run(
            name, code, (description or "").strip()
        )
    except (AgentError, LLMError) as exc:
        return ToolResult("error", str(exc))
    return ToolResult("ok", explanation=explanation)


def review_code(language: str, code: str, description: str = "", reviewer=None) -> ToolResult:
    """Review pasted code for logic, syntax, readability and quality problems."""
    name, error = _check_input(language, code)
    if error:
        return ToolResult("invalid", error)
    reqs = Requirements(
        status="clear",
        task_summary=(description or "").strip() or NOT_STATED,
        input_format=NOT_STATED,
        output_format=NOT_STATED,
    )
    try:
        review = (reviewer or CodeReviewer()).run(name, reqs, code)
    except (AgentError, LLMError) as exc:
        return ToolResult("error", str(exc))
    return ToolResult("ok", review=review)


# ----------------------------------------------------------------------
# Debug
# ----------------------------------------------------------------------
@dataclass
class DebugOutcome:
    # fixed | no_problem | unverified | failed | invalid | error
    status: str
    message: str
    code: str = ""
    diagnoses: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


def _evidence(problem: str, evidence: str) -> str:
    parts = []
    if problem:
        parts.append(f"Problem described by the user: {problem}")
    if evidence:
        parts.append(evidence)
    return "\n".join(parts) or "The program does not work correctly."


def debug_code(
    language: str,
    code: str,
    problem: str = "",
    sample_input: str = "",
    expected_output: str = "",
    *,
    debugger=None,
    tester=None,
    runner=None,
    sandbox_check=None,
    on_event: Callable[[str], None] | None = None,
    max_attempts: int | None = None,
) -> DebugOutcome:
    """Run the pasted code, find what is wrong, fix it and run it again to check the fix.

    - With `expected_output`, the fix must print exactly that for `sample_input`.
    - Without it, the fix must at least run without crashing or timing out.
    """
    debugger = debugger or DebuggingAgent()
    tester = tester or TestingAgent()
    runner = runner or run_code
    sandbox_check = sandbox_check or check_sandbox
    limit = max_attempts if max_attempts is not None else settings.max_debug_retries

    events: list[str] = []

    def note(text: str) -> None:
        events.append(text)
        log.info(text)
        if on_event:
            on_event(text)

    def outcome(status: str, message: str, **extra) -> DebugOutcome:
        return DebugOutcome(status=status, message=message, events=events, **extra)

    name, error = _check_input(language, code)
    if error:
        return outcome("invalid", error)
    
    harmful = check_harmful(problem or "")
    if not harmful.ok:
        return outcome("invalid", harmful.message)

    ok, sandbox_message = sandbox_check()
    if not ok:
        note("Sandbox unavailable; stopping")
        return outcome("error", sandbox_message, code=code)

    stdin = sample_input or ""
    if stdin and not stdin.endswith("\n"):
        stdin += "\n"
    has_expected = bool((expected_output or "").strip())
    scenario = Scenario(
        name="your example",
        description="Example given by the user",
        input=stdin,
        expected_output=expected_output or "",
    )

    def check(candidate: str) -> tuple[bool, str, bool]:
        """Run the program. Returns (passed, evidence text, sandbox problem)."""
        if has_expected:
            report = tester.run(name, candidate, [scenario])
            return report.all_passed, report.failures_as_text(), report.has_sandbox_problem
        res = runner(name, candidate, stdin=stdin)
        if res.error in SANDBOX_PROBLEMS:
            return False, res.stderr, True
        if res.success:
            return True, "", False
        if res.timed_out:
            text = "The program was stopped because it ran too long (possible infinite loop)."
        else:
            text = f"The program crashed or failed to compile. Error output:\n{res.stderr.strip()}"
        return False, f"Input given to the program: {stdin!r}\n{text}", False

    problem = (problem or "").strip()
    reqs = Requirements(
        status="clear",
        task_summary=problem or "Fix the errors in this program so that it runs correctly.",
        input_format=NOT_STATED,
        output_format=NOT_STATED,
    )

    try:
        passed, evidence, sandbox_problem = check(code)
        if sandbox_problem:
            return outcome("error", SANDBOX_STOPPED, code=code)
        note("Your program ran without problems" if passed else "Your program fails on the example")

        # Nothing wrong and nothing reported
        if passed and not problem:
            if has_expected:
                message = (
                    "Your program prints the expected output for your example, and no other "
                    "problem was described, so there is nothing to fix."
                )
            else:
                message = (
                    "Your program ran without errors on the input I used. Describe what is "
                    "wrong, or give an example input with the expected output, and I can "
                    "look deeper."
                )
            return outcome("no_problem", message, code=code)

        # The user reports a problem that we cannot reproduce: one best-effort attempt
        if passed:
            fix = debugger.run(name, reqs, code, _evidence(problem, ""), previous_attempts=[])
            note(f"Debug attempt 1: {fix.diagnosis}")
            return outcome(
                "unverified",
                "Your program ran fine on the example I tried, so I could not reproduce the "
                "problem. The suggestion below is a best effort that I could NOT verify. "
                "Please test it yourself.",
                code=fix.code if fix.changed and not fix.test_suspect else code,
                diagnoses=[fix.diagnosis],
            )

        # The normal case: it fails, so fix it and prove the fix
        current, notes, diagnoses = code, [], []
        for attempt in range(1, limit + 1):
            fix = debugger.run(
                name, reqs, current, _evidence(problem, evidence), previous_attempts=notes
            )
            diagnoses.append(fix.diagnosis)
            notes.append(fix.diagnosis)
            note(f"Debug attempt {attempt}: {fix.diagnosis}")

            if fix.test_suspect:
                return outcome(
                    "unverified",
                    "The debugging agent thinks your expected output may be wrong, because the "
                    "code seems to follow the described behaviour. Please double-check it.",
                    code=code,
                    diagnoses=diagnoses,
                )
            if not fix.changed:
                notes.append(
                    "You returned the code UNCHANGED, which fixes nothing. The code must change."
                )
                note("The debugging agent returned the code unchanged; trying again")
                continue

            passed, evidence, sandbox_problem = check(fix.code)
            if sandbox_problem:
                return outcome("error", SANDBOX_STOPPED, code=code, diagnoses=diagnoses)
            current = fix.code
            if passed:
                if has_expected:
                    how = "The program now prints the expected output for your example."
                else:
                    how = (
                        "The program now runs without errors on your input. This proves it no "
                        "longer crashes, but not that its output is correct."
                    )
                note(f"Attempt {attempt} fixed it")
                return outcome(
                    "fixed",
                    f"Fixed after {attempt} attempt(s). {how}",
                    code=current,
                    diagnoses=diagnoses,
                )
            note(f"Attempt {attempt} still fails")

        return outcome(
            "failed",
            f"I could not fix the program after {len(diagnoses)} attempt(s). "
            "The latest version is shown below, but it still fails.",
            code=current,
            diagnoses=diagnoses,
        )
    except (AgentError, LLMError) as exc:
        note(f"Error: {exc}")
        return outcome("error", str(exc), code=code)
    except Exception as exc:  # unexpected bug: report it, do not crash
        log.exception("unexpected debugging error")
        return outcome("error", f"Unexpected error: {exc}", code=code)