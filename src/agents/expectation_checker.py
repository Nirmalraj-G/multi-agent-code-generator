from pydantic import BaseModel, field_validator

from src.agents.base_agent import BaseAgent
from src.agents.requirement_analyzer import Requirements


class Verdict(BaseModel):
    reasoning: str = ""
    correct_output: str

    @field_validator("reasoning", mode="before")
    @classmethod
    def _reasoning_to_str(cls, value):
        return "" if value is None else str(value)

    @field_validator("correct_output", mode="before")
    @classmethod
    def _output_to_str(cls, value):
        if value is None:
            raise ValueError("correct_output is required")
        return str(value)


class ExpectationChecker(BaseAgent):
    """Works out the correct output for one input WITHOUT seeing the test's expected output
    or the program's actual output, so neither of them can influence the answer."""

    name = "expectation_checker"
    prompt_file = "expectation_check.txt"
    system_prompt = (
        "You are a careful engineer who works out exact program outputs by hand. "
        "You reply only with valid JSON."
    )

    def expected_output(self, requirements: Requirements, input_text: str) -> str:
        prompt = self.load_prompt(
            task_summary=requirements.task_summary,
            input_format=requirements.input_format,
            output_format=requirements.output_format,
            input_text=input_text.rstrip("\n"),
        )
        verdict = self.ask_json(prompt, Verdict, temperature=0.0)
        return verdict.correct_output