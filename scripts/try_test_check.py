from src.agents.expectation_checker import ExpectationChecker
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import Scenario, TestingAgent
from src.workflow.arbitration import arbitrate

REQS = Requirements(
    status="clear",
    task_summary=(
        "The program reads an integer n and prints 'Negative' if n is negative, "
        "'Even' if n is even, and 'Odd' otherwise."
    ),
    input_format="A single integer n on one line.",
    output_format="Negative, Even or Odd on one line.",
)

SCENARIOS = [
    Scenario(name="positive odd", input="7", expected_output="Odd"),
    Scenario(name="positive even", input="4", expected_output="Even"),
    Scenario(name="negative odd", input="-3", expected_output="Negative"),
    Scenario(name="WRONG: zero", input="0", expected_output="Odd"),
    Scenario(name="WRONG: negative even", input="-4", expected_output="Even"),
]

GOOD_CODE = """n = int(input())
if n < 0:
    print("Negative")
elif n % 2 == 0:
    print("Even")
else:
    print("Odd")
"""

BUGGY_CODE = """n = int(input())
if n < 0:
    print("Negative")
else:
    print("Even")
"""

tester, checker = TestingAgent(), ExpectationChecker()


def show_report(report) -> None:
    for r in report.results:
        mark = "PASS" if r.passed else "FAIL"
        print(
            f"  [{mark}] {r.scenario.name}: input={r.scenario.input.strip()!r} "
            f"expected={r.scenario.expected_output.strip()!r} actual={r.actual_output.strip()!r}"
        )
    print(f"  => {report.passed_count}/{report.total} passed")


def demo(title: str, code: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")
    print("Before the check:")
    report = tester.run("python", code, SCENARIOS)
    show_report(report)

    outcome = arbitrate(report, SCENARIOS, REQS, checker)
    print("\nThe checker's decisions:")
    for note in outcome.corrected:
        print("  -", note)
    if not outcome.corrected:
        print("  (no test was corrected)")
    if outcome.skipped:
        print("  checker problem:", outcome.skipped)

    print("\nAfter the check:")
    show_report(tester.run("python", code, outcome.scenarios))


demo("PART 1: correct code, two wrong tests", GOOD_CODE)
demo("PART 2: buggy code, two wrong tests and one real bug", BUGGY_CODE)