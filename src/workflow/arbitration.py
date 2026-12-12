"""A second opinion on failing tests: is the CODE wrong, or is the TEST wrong?"""

from dataclasses import dataclass, field

from src.agents.base_agent import AgentError
from src.agents.testing_agent import Scenario, ScenarioReport, outputs_match
from src.llm.client import LLMError

MAX_CHECKS = 3  # at most this many failing tests are double-checked per run


@dataclass
class Arbitration:
    scenarios: list[Scenario]
    corrected: list[str] = field(default_factory=list)  # one note per corrected test
    skipped: str | None = None  # set when the checker could not be used


def arbitrate(
    report: ScenarioReport,
    scenarios: list[Scenario],
    requirements,
    checker,
    max_checks: int = MAX_CHECKS,
) -> Arbitration:
    """Correct a test only when the checker's independent answer equals the program's
    actual output and differs from the test's expected output."""
    updated = list(scenarios)
    corrected: list[str] = []
    skipped: str | None = None
    checked = 0

    for index, result in enumerate(report.results):
        if result.passed:
            continue
        # A crash, a timeout or a broken sandbox is a code or environment problem,
        # never a wrong expectation.
        if (
            result.error
            or result.timed_out
            or result.stderr.strip()
            or result.exit_code not in (0, None)
        ):
            continue
        if checked >= max_checks:
            break
        checked += 1

        try:
            independent = checker.expected_output(requirements, result.scenario.input)
        except (AgentError, LLMError) as exc:
            skipped = str(exc)
            break

        agrees_with_code = outputs_match(independent, result.actual_output)
        agrees_with_test = outputs_match(independent, result.scenario.expected_output)
        if agrees_with_code and not agrees_with_test:
            old = result.scenario
            updated[index] = old.model_copy(update={"expected_output": result.actual_output})
            corrected.append(
                f"Test '{old.name}' expected {old.expected_output.strip()!r}, but the "
                f"specification gives {result.actual_output.strip()!r}, so the test was corrected"
            )

    return Arbitration(scenarios=updated, corrected=corrected, skipped=skipped)