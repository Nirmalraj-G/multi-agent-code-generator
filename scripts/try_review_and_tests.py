from src.agents.code_generator import CodeGenerator
from src.agents.code_reviewer import CodeReviewer
from src.agents.requirement_analyzer import RequirementAnalyzer
from src.agents.testing_agent import TestingAgent

TASK = "Write a program that reads an integer n and prints Yes if n is prime, otherwise No"

# Deliberate bug: it treats 1 as a prime number
BUGGY_CODE = """n = int(input())
if n < 1:
    print("No")
else:
    ok = True
    for i in range(2, n):
        if n % i == 0:
            ok = False
    print("Yes" if ok else "No")
"""


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


def show_review(review) -> None:
    print("Summary:", review.summary)
    print(review.issues_as_text())
    print("needs_revision:", review.needs_revision)


def show_report(report) -> None:
    for r in report.results:
        mark = "PASS" if r.passed else "FAIL"
        print(f"[{mark}] {r.scenario.name}: input={r.scenario.input!r} "
              f"expected={r.scenario.expected_output!r} actual={r.actual_output.strip()!r}")
    print(f"=> {report.passed_count}/{report.total} passed")


analyzer, generator = RequirementAnalyzer(), CodeGenerator()
reviewer, tester = CodeReviewer(), TestingAgent()

show("Specification")
reqs = analyzer.run(TASK, "python")
print(reqs.model_dump_json(indent=2))

show("Generated test cases")
scenarios = tester.generate(reqs)
for s in scenarios:
    print(f"- {s.name}: input={s.input!r} expected={s.expected_output!r}")

show("GOOD code: generate, review, test")
good_code = generator.run("python", reqs)
print(good_code)
show_review(reviewer.run("python", reqs, good_code))
show_report(tester.run("python", good_code, scenarios))

show("BUGGY code: review, test")
print(BUGGY_CODE)
show_review(reviewer.run("python", reqs, BUGGY_CODE))
buggy_report = tester.run("python", BUGGY_CODE, scenarios)
show_report(buggy_report)
print("\nFailure text that the Debugging Agent will receive in Step 8:")
print(buggy_report.failures_as_text())