"""Code conversion between languages, verified by running both programs."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, field_validator

from src.agents.base_agent import AgentError, BaseAgent
from src.agents.code_generator import LANGUAGE_RULES
from src.agents.debugging_agent import DebuggingAgent
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import Scenario, ScenarioReport, TestingAgent
from src.config import settings
from src.features.conversion_hints import explain_failures, hints_for
from src.llm.client import LLMError
from src.sandbox.executor import check_sandbox, run_code
from src.sandbox.languages import UnsupportedLanguageError, get_language
from src.utils.logger import get_logger
from src.utils.parsing import strip_code_fences

log = get_logger("converter")

# Inputs where languages often disagree. They are ALWAYS tried, in addition to the
# inputs the LLM designs. Any input the original program cannot handle is dropped.
TRAP_INPUTS = [
    "\n", "0\n", "-5\n", "-7 2\n", "7 -2\n", "  3   1  2  \n",
    # typical program shapes, so the check still means something when the model cannot design inputs
    "5\n", "3 5\n", "10 3\n", "1.5 2.5\n", "1 2 3\n", "hello world\n",
]
# A conversion is called "verified" only when at least this many inputs could be compared.
MIN_VERIFIED_INPUTS = 4


class InputSuite(BaseModel):
    """Test inputs (text for standard input) designed for a program."""

    inputs: list[str] = Field(default_factory=list)

    @field_validator("inputs", mode="before")
    @classmethod
    def _clean(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            text = "" if item is None else str(item)
            if text and not text.endswith("\n"):
                text += "\n"
            if text not in seen:
                seen.add(text)
                cleaned.append(text)
        return cleaned

    @field_validator("inputs")
    @classmethod
    def _not_empty(cls, value):
        if not value:
            raise ValueError("at least one input is required")
        return value


class CodeConverter(BaseAgent):
    name = "code_converter"
    prompt_file = "converter.txt"
    system_prompt = (
        "You are an expert polyglot programmer who converts code between "
        "languages without changing its behaviour."
    )

    def run(self, source_language: str, target_language: str, code: str) -> str:
        source = get_language(source_language)
        target = get_language(target_language)
        prompt = self.load_prompt(
            source_name=source.name,
            target_name=target.name,
            code=code,
            target_rules=LANGUAGE_RULES[target.name],
            hints=hints_for(source.name, target.name, code) or "none",
        )
        converted = strip_code_fences(self.ask_text(prompt, temperature=0.1))
        if not converted.strip():
            raise AgentError("The converter returned an empty answer.")
        return converted


class InputDesigner(BaseAgent):
    name = "input_designer"
    prompt_file = "conversion_inputs.txt"
    system_prompt = "You are a meticulous QA engineer. You reply only with valid JSON."

    def run(self, language: str, code: str, count: int = 6) -> list[str]:
        spec = get_language(language)
        prompt = self.load_prompt(language_name=spec.name, code=code, count=count)
        suite = self.ask_json(prompt, InputSuite, temperature=0.2)
        return suite.inputs[:8]


@dataclass
class ConversionResult:
    # verified | unverified | failed | invalid | error
    status: str
    message: str
    source_language: str = ""
    target_language: str = ""
    code: str = ""
    report: ScenarioReport | None = None
    attempts: int = 0
    events: list[str] = field(default_factory=list)


class ConversionPipeline:
    """Converts code, then proves the new program behaves like the old one."""

    def __init__(
        self,
        converter=None,
        designer=None,
        tester=None,
        debugger=None,
        runner=None,
        sandbox_check=None,
    ) -> None:
        self.converter = converter or CodeConverter()
        self.designer = designer or InputDesigner()
        self.tester = tester or TestingAgent()
        self.debugger = debugger or DebuggingAgent()
        self.runner = runner or run_code
        self.sandbox_check = sandbox_check or check_sandbox

    def convert(
        self,
        source_language: str,
        target_language: str,
        code: str,
        on_event: Callable[[str], None] | None = None,
    ) -> ConversionResult:
        events: list[str] = []

        def note(text: str) -> None:
            events.append(text)
            log.info(text)
            if on_event:
                on_event(text)

        def result(status: str, message: str, **extra) -> ConversionResult:
            return ConversionResult(status=status, message=message, events=events, **extra)

        # --- cheap checks first (no LLM, no Docker) ---
        try:
            source = get_language(source_language)
            target = get_language(target_language)
        except UnsupportedLanguageError as exc:
            return result("invalid", str(exc))
        if source.name == target.name:
            return result(
                "invalid",
                "The source and target languages are the same. Choose a different target language.",
            )
        if not (code or "").strip():
            return result("invalid", "No code was provided to convert.")

        ok, problem = self.sandbox_check()
        if not ok:
            note("Sandbox unavailable; stopping")
            return result("error", problem)

        try:
            return self._convert(source, target, code, note, result)
        except (AgentError, LLMError) as exc:
            note(f"Error: {exc}")
            return result("error", str(exc))
        except Exception as exc:  # unexpected bug: report it, do not crash
            log.exception("unexpected conversion error")
            return result("error", f"Unexpected error: {exc}")

    # ------------------------------------------------------------------
    def _baseline(self, language: str, code: str, inputs: list[str]) -> list[Scenario]:
        """Run the ORIGINAL program; its real output becomes the expected output."""

        def run_one(item):
            index, stdin = item
            return index, stdin, self.runner(language, code, stdin=stdin)

        with ThreadPoolExecutor(max_workers=3) as pool:
            runs = list(pool.map(run_one, enumerate(inputs, 1)))

        scenarios = []
        for index, stdin, res in runs:
            if not res.success:  # the original crashed on this input: not a useful reference
                continue
            scenarios.append(
                Scenario(
                    name=f"input {index}",
                    description="Output of the original program",
                    input=stdin,
                    expected_output=res.stdout,
                )
            )
        return scenarios

    def _convert(self, source, target, code, note, result) -> ConversionResult:
        names = dict(source_language=source.name, target_language=target.name)

        # 1. Test inputs: designed by the LLM (optional) plus the fixed trap inputs
        try:
            designed = self.designer.run(source.name, code)
        except (AgentError, LLMError) as exc:
            note(f"Could not design extra test inputs ({exc}); using the standard trap inputs only")
            designed = []
        inputs = list(dict.fromkeys(designed + TRAP_INPUTS))  # no duplicates, order kept
        note(
            f"Designed {len(designed)} test input(s) by reading the original {source.name} "
            f"program and added {len(inputs) - len(designed)} standard trap input(s)"
        )

        # 2. Reference outputs come from really running the original program
        scenarios = self._baseline(source.name, code, inputs)
        note(
            f"Ran the original program: {len(scenarios)} of {len(inputs)} "
            "input(s) gave usable reference output"
        )

        # 3. Convert
        converted = self.converter.run(source.name, target.name, code)
        note(f"Converted to {target.name} ({len(converted.splitlines())} lines)")

        if not scenarios:
            return result(
                "unverified",
                "The code was converted, but the original program could not be run on any "
                "test input, so the conversion is NOT verified. Please test it yourself.",
                code=converted,
                **names,
            )

        # 4. Verify
        report = self.tester.run(target.name, converted, scenarios)
        note(f"Tests on the {target.name} version: {report.passed_count}/{report.total} passed")

        # The debugger is told the goal: behave exactly like the original program.
        hints = hints_for(source.name, target.name, code)
        goal = Requirements(
            status="clear",
            task_summary=(
                f"Convert the {source.name} program below so that the {target.name} version "
                f"prints exactly the same output for the same input.\n"
                f"Trace the original program and the {target.name} program by hand on the "
                f"failing input and find the exact step where they behave differently.\n"
                f"Original {source.name} program:\n{code}"
                + (f"\nKnown language differences to apply:\n{hints}" if hints else "")
            ),
            input_format="Same as the original program.",
            output_format="Same as the original program.",
        )

        # 5. Fix loop. We remember the BEST version and go back to it if a fix makes things worse.
        best_code, best_report = converted, report
        attempts = 0
        sandbox_down = False
        notes: list[str] = []

        while (
            not report.all_passed
            and not report.has_sandbox_problem
            and attempts < settings.max_debug_retries
        ):
            attempts += 1
            evidence = report.failures_as_text()
            analysis = explain_failures(report)
            if analysis:
                evidence += "\n\n" + analysis
            fix = self.debugger.run(
                target.name, goal, converted, evidence, previous_attempts=notes
            )
            note(f"Debug attempt {attempts}: {fix.diagnosis}")
            notes.append(fix.diagnosis)

            if fix.test_suspect:
                note("The debugging agent believes the reference output may be wrong; stopping")
                break
            if not fix.changed:
                notes.append(
                    "You returned the code UNCHANGED, which fixes nothing. "
                    "The code must change to fix the failing inputs."
                )
                note("The debugging agent returned the code unchanged; trying again")
                continue

            new_report = self.tester.run(target.name, fix.code, scenarios)
            note(
                f"Tests on the {target.name} version: "
                f"{new_report.passed_count}/{new_report.total} passed"
            )
            if new_report.has_sandbox_problem:
                sandbox_down = True
                break

            if new_report.passed_count > best_report.passed_count:
                best_code, best_report = fix.code, new_report
                converted, report = fix.code, new_report
            elif new_report.passed_count == best_report.passed_count:
                converted, report = fix.code, new_report  # sideways: keep exploring
            else:
                note("That change made things worse; going back to the best version so far")
                notes.append(
                    "That attempt made MORE tests fail than before. Do not repeat that idea."
                )
                converted, report = best_code, best_report

        extra = dict(code=best_code, report=best_report, attempts=attempts, **names)
        if sandbox_down or best_report.has_sandbox_problem:
            return result(
                "error",
                "The sandbox stopped working during verification. "
                "Please make sure Docker Desktop is running.",
                **extra,
            )
        if best_report.all_passed:
            if best_report.total < MIN_VERIFIED_INPUTS:
                return result(
                    "unverified",
                    f"The {target.name} version matched the original on all {best_report.total} "
                    "input(s) that could be compared, but that is too few to call the conversion "
                    "verified. Please test it yourself with more inputs.",
                    **extra,
                )
            how = "on the first try" if attempts == 0 else f"after {attempts} fix attempt(s)"
            return result(
                "verified",
                f"Verified {how}: the {target.name} version prints the same output as the "
                f"original {source.name} program on all {best_report.total} test inputs.",
                **extra,
            )
        return result(
            "failed",
            f"The converted program still differs from the original on "
            f"{len(best_report.failures())} of {best_report.total} test input(s) after "
            f"{attempts} fix attempt(s). The best version and the differences are shown below.",
            **extra,
        )