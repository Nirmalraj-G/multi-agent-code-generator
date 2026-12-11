from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field, field_validator

from src.agents.base_agent import BaseAgent
from src.agents.requirement_analyzer import Requirements
from src.sandbox.executor import run_code

SANDBOX_PROBLEMS = {"sandbox_unavailable", "docker_not_found"}


def _normalize(text: str) -> str:
    """Ignore trailing spaces and blank lines at the edges, nothing else."""
    return "\n".join(line.rstrip() for line in (text or "").strip().splitlines())


def outputs_match(actual: str, expected: str) -> bool:
    return _normalize(actual) == _normalize(expected)


class Scenario(BaseModel):
    """One test case: text for standard input and the expected standard output."""

    name: str = "test"
    description: str = ""
    input: str = ""
    expected_output: str = ""

    @field_validator("name", "description", "input", "expected_output", mode="before")
    @classmethod
    def _to_str(cls, value):
        return "" if value is None else str(value)

    @field_validator("input")
    @classmethod
    def _end_with_newline(cls, value: str) -> str:
        return value if not value or value.endswith("\n") else value + "\n"


class ScenarioSuite(BaseModel):
    test_cases: list[Scenario] = Field(default_factory=list)

    @field_validator("test_cases")
    @classmethod
    def _not_empty(cls, value):
        if not value:
            raise ValueError("at least one test case is required")
        return value


class ScenarioResult(BaseModel):
    scenario: Scenario
    passed: bool
    actual_output: str = ""
    stderr: str = ""
    exit_code: int | None = None
    timed_out: bool = False
    error: str | None = None


class ScenarioReport(BaseModel):
    results: list[ScenarioResult] = Field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed_count(self) -> int:
        return sum(r.passed for r in self.results)

    @property
    def all_passed(self) -> bool:
        return self.total > 0 and self.passed_count == self.total

    @property
    def has_sandbox_problem(self) -> bool:
        return any(r.error in SANDBOX_PROBLEMS for r in self.results)

    def failures(self) -> list[ScenarioResult]:
        return [r for r in self.results if not r.passed]

    def failures_as_text(self) -> str:
        """Readable failure list; the Debugging Agent (Step 8) will receive this."""
        if self.all_passed:
            return "All tests passed."
        lines = []
        for r in self.failures():
            s = r.scenario
            lines.append(f"Test '{s.name}' ({s.description})")
            lines.append(f"  input: {s.input!r}")
            lines.append(f"  expected: {s.expected_output!r}")
            if r.timed_out:
                lines.append("  result: TIMED OUT (possible infinite loop or very slow code)")
            elif r.exit_code not in (0, None) or r.stderr.strip():
                lines.append(f"  result: crashed or failed to compile. Error:\n{r.stderr.strip()}")
            else:
                lines.append(f"  actual: {r.actual_output!r}")
        return "\n".join(lines)


class TestingAgent(BaseAgent):
    __test__ = False  # stops pytest from mistaking this class for a test class

    name = "testing_agent"
    prompt_file = "test_generator.txt"
    system_prompt = (
        "You are a meticulous QA engineer. You reply only with valid JSON."
    )

    def generate(self, requirements: Requirements, count: int = 6) -> list[Scenario]:
        """Create test cases from the specification (not from the code)."""
        prompt = self.load_prompt(
            task_summary=requirements.task_summary,
            input_format=requirements.input_format,
            output_format=requirements.output_format,
            edge_cases="; ".join(requirements.edge_cases) or "none listed",
            count=count,
        )
        suite = self.ask_json(prompt, ScenarioSuite, temperature=0.2)
        unique: list[Scenario] = []
        seen_inputs: set[str] = set()
        for case in suite.test_cases:
            if case.input in seen_inputs:
                continue  # skip duplicate inputs
            seen_inputs.add(case.input)
            unique.append(case)
        cases = unique[:8]
        self.log.info("generated %d test case(s)", len(cases))
        return cases

    def run(
        self,
        language: str,
        code: str,
        scenarios: list[Scenario],
        timeout: int | None = None,
    ) -> ScenarioReport:
        """Run every test case in the sandbox (a few at a time) and compare outputs."""

        def run_one(scenario: Scenario) -> ScenarioResult:
            res = run_code(language, code, stdin=scenario.input, timeout=timeout)
            passed = res.success and outputs_match(res.stdout, scenario.expected_output)
            return ScenarioResult(
                scenario=scenario,
                passed=passed,
                actual_output=res.stdout,
                stderr=res.stderr,
                exit_code=res.exit_code,
                timed_out=res.timed_out,
                error=res.error,
            )

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(run_one, scenarios))

        report = ScenarioReport(results=results)
        self.log.info("tests: %d/%d passed", report.passed_count, report.total)
        return report