from typing import Literal

from pydantic import BaseModel, Field, field_validator

from src.agents.base_agent import BaseAgent
from src.agents.requirement_analyzer import Requirements
from src.sandbox.languages import get_language

_SEVERITY_ALIASES = {
    "blocker": "critical", "high": "critical", "error": "critical",
    "medium": "major", "warning": "major",
    "low": "minor", "info": "minor", "style": "minor", "suggestion": "minor",
}


class Issue(BaseModel):
    severity: Literal["critical", "major", "minor"]
    category: str = "other"
    description: str
    suggestion: str = ""

    @field_validator("severity", mode="before")
    @classmethod
    def _normalize_severity(cls, value):
        text = str(value).strip().lower()
        return _SEVERITY_ALIASES.get(text, text)

    @field_validator("category", "suggestion", mode="before")
    @classmethod
    def _none_to_default(cls, value):
        return "" if value is None else str(value)


class ReviewResult(BaseModel):
    summary: str = ""
    issues: list[Issue] = Field(default_factory=list)

    @field_validator("issues", mode="before")
    @classmethod
    def _none_to_list(cls, value):
        return [] if value is None else value

    @property
    def needs_revision(self) -> bool:
        """We decide this in code, not by trusting the model's verdict."""
        return any(i.severity in ("critical", "major") for i in self.issues)

    def issues_as_text(self) -> str:
        if not self.issues:
            return "No issues found."
        return "\n".join(
            f"- [{i.severity}/{i.category}] {i.description} Fix: {i.suggestion}"
            for i in self.issues
        )


def _bullets(items: list[str]) -> str:
    return "; ".join(items) if items else "none"


class CodeReviewer(BaseAgent):
    name = "code_reviewer"
    prompt_file = "reviewer.txt"
    system_prompt = (
        "You are a strict but fair senior code reviewer. "
        "You reply only with valid JSON."
    )

    def run(self, language: str, requirements: Requirements, code: str) -> ReviewResult:
        spec = get_language(language)
        prompt = self.load_prompt(
            language_name=spec.name,
            task_summary=requirements.task_summary,
            input_format=requirements.input_format,
            output_format=requirements.output_format,
            constraints=_bullets(requirements.constraints),
            edge_cases=_bullets(requirements.edge_cases),
            code=code,
        )
        result = self.ask_json(prompt, ReviewResult)
        self.log.info(
            "review done: %d issue(s), needs_revision=%s",
            len(result.issues), result.needs_revision,
        )
        return result