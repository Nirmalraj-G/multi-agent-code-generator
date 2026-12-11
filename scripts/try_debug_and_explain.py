from src.agents.debugging_agent import DebuggingAgent
from src.agents.explanation_agent import ExplanationAgent
from src.agents.requirement_analyzer import Requirements
from src.agents.testing_agent import Scenario, TestingAgent

MAX_ATTEMPTS = 3

# ---------- Case A: logic bug (Python treats 1 as prime) ----------
PRIME_REQS = Requirements(
    status="clear",
    task_summary="Read an integer n and print Yes if n is prime, otherwise No.",
    input_format="A single integer n on one line.",
    output_format="Yes or No on one line.",
    edge_cases=["0, 1 and negative numbers are not prime"],
)
PRIME_TESTS = [
    Scenario(name="seven", input="7", expected_output="Yes"),
    Scenario(name="ten", input="10", expected_output="No"),
    Scenario(name="two", input="2", expected_output="Yes"),
    Scenario(name="one", input="1", expected_output="No"),
    Scenario(name="zero", input="0", expected_output="No"),
    Scenario(name="negative", input="-3", expected_output="No"),
    Scenario(name="twenty-three", input="23", expected_output="Yes"),
]
PRIME_BUGGY = """n = int(input())
if n < 1:
    print("No")
else:
    ok = True
    for i in range(2, n):
        if n % i == 0:
            ok = False
    print("Yes" if ok else "No")
"""

# ---------- Case B: compile error (Java, missing semicolon) ----------
EVEN_REQS = Requirements(
    status="clear",
    task_summary="Read an integer n and print Even if n is even, otherwise Odd.",
    input_format="A single integer n on one line.",
    output_format="Even or Odd on one line.",
)
EVEN_TESTS = [
    Scenario(name="four", input="4", expected_output="Even"),
    Scenario(name="seven", input="7", expected_output="Odd"),
    Scenario(name="zero", input="0", expected_output="Even"),
    Scenario(name="negative odd", input="-3", expected_output="Odd"),
    Scenario(name="ten", input="10", expected_output="Even"),
]
EVEN_BROKEN_JAVA = """import java.util.Scanner;

public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        int n = sc.nextInt()
        System.out.println(n % 2 == 0 ? "Even" : "Odd");
    }
}
"""

tester, debugger, explainer = TestingAgent(), DebuggingAgent(), ExplanationAgent()


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


def debug_loop(language, code, reqs, scenarios):
    attempts: list[str] = []
    report = tester.run(language, code, scenarios)
    print(f"Initial run: {report.passed_count}/{report.total} passed")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if report.all_passed:
            break
        if report.has_sandbox_problem:
            print("Sandbox problem (is Docker running?). Stopping.")
            break
        result = debugger.run(
            language, reqs, code, report.failures_as_text(), previous_attempts=attempts
        )
        print(f"\n--- Attempt {attempt} ---\nDiagnosis: {result.diagnosis}")
        if result.test_suspect or not result.changed:
            print("The agent changed nothing or suspects the test. Stopping.")
            break
        code = result.code
        attempts.append(result.diagnosis)
        report = tester.run(language, code, scenarios)
        print(f"After fix: {report.passed_count}/{report.total} passed")
    print("\nFinal status:", "ALL TESTS PASSED" if report.all_passed else "STILL FAILING")
    return code, report


show("CASE A: Python logic bug")
print(PRIME_BUGGY)
fixed_code, _ = debug_loop("python", PRIME_BUGGY, PRIME_REQS, PRIME_TESTS)
print("\n--- final code ---")
print(fixed_code)

show("CASE B: Java compile error")
print(EVEN_BROKEN_JAVA)
java_code, _ = debug_loop("java", EVEN_BROKEN_JAVA, EVEN_REQS, EVEN_TESTS)
print("\n--- final code ---")
print(java_code)

show("EXPLANATION of the final Python code")
print(explainer.run("python", fixed_code, PRIME_REQS.task_summary).to_markdown())