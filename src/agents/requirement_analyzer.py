from typing import Literal

from pydantic import BaseModel, Field, field_validator

from src.agents.base_agent import BaseAgent
from src.sandbox.languages import UnsupportedLanguageError, get_language
from src.utils.validators import check_request, clean_text


class Requirements(BaseModel):
    status: Literal["clear", "needs_clarification", "invalid"]
    clarifying_question: str | None = None
    reason: str | None = None
    task_summary: str = ""
    input_format: str = ""
    output_format: str = ""
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    edge_cases: list[str] = Field(default_factory=list)

    @field_validator("task_summary", "input_format", "output_format", mode="before")
    @classmethod
    def _none_to_empty_str(cls, value):
        return "" if value is None else value

    @field_validator("constraints", "assumptions", "edge_cases", mode="before")
    @classmethod
    def _none_to_empty_list(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return value


class RequirementAnalyzer(BaseAgent):
    name = "requirement_analyzer"
    prompt_file = "analyzer.txt"
    system_prompt = (
        "You are a careful software requirements analyst. "
        "You reply only with valid JSON."
    )

    def run(self, request: str, language: str) -> Requirements:
        request = clean_text(request)

        # Cheap checks first: no LLM call is needed for bad or harmful input
        check = check_request(request)
        if not check.ok:
            if check.status == "needs_clarification":
                return Requirements(
                    status="needs_clarification", clarifying_question=check.message
                )
            return Requirements(status="invalid", reason=check.message)
        try:
            spec = get_language(language)
        except UnsupportedLanguageError as exc:
            return Requirements(status="invalid", reason=str(exc))

        prompt = self.load_prompt(language=spec.name, request=request)
        result = self.ask_json(prompt, Requirements)

        if result.status == "clear" and not result.task_summary:
            result.task_summary = request
        if result.status == "needs_clarification" and not result.clarifying_question:
            result.clarifying_question = "Could you describe the task in more detail?"

        self.log.info("analysis status: %s", result.status)
        return result