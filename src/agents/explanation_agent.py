from pydantic import BaseModel, Field, field_validator, model_validator

from src.agents.base_agent import BaseAgent
from src.sandbox.languages import get_language


class ExplanationResult(BaseModel):
    overview: str = ""
    steps: list[str] = Field(default_factory=list)
    time_complexity: str = "unknown"
    space_complexity: str = "unknown"
    complexity_reasoning: str = ""
    optimization_suggestions: list[str] = Field(default_factory=list)

    @field_validator("overview", "complexity_reasoning", mode="before")
    @classmethod
    def _to_str(cls, value):
        return "" if value is None else str(value)

    @field_validator("time_complexity", "space_complexity", mode="before")
    @classmethod
    def _complexity(cls, value):
        text = "" if value is None else str(value).strip()
        return text or "unknown"

    @field_validator("steps", "optimization_suggestions", mode="before")
    @classmethod
    def _to_list(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value]

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.overview and not self.steps:
            raise ValueError("the explanation is empty")
        return self

    def to_markdown(self) -> str:
        parts = []
        if self.overview:
            parts.append(f"**Overview**\n\n{self.overview}")
        if self.steps:
            numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(self.steps, 1))
            parts.append(f"**How it works**\n\n{numbered}")
        complexity = (
            "**Complexity (estimated)**\n\n"
            f"- Time: {self.time_complexity}\n- Space: {self.space_complexity}"
        )
        if self.complexity_reasoning:
            complexity += f"\n- Why: {self.complexity_reasoning}"
        parts.append(complexity)
        if self.optimization_suggestions:
            ideas = "\n".join(f"- {s}" for s in self.optimization_suggestions)
            parts.append(f"**Optimization ideas**\n\n{ideas}")
        return "\n\n".join(parts)


class ExplanationAgent(BaseAgent):
    name = "explanation_agent"
    prompt_file = "explainer.txt"
    system_prompt = (
        "You are a patient programming teacher. You reply only with valid JSON."
    )

    def run(self, language: str, code: str, task_summary: str = "") -> ExplanationResult:
        """Explain code. Works for generated code and for code pasted by the user."""
        spec = get_language(language)
        task_line = (
            f"The program is meant to: {task_summary}"
            if task_summary
            else "The purpose of the program is not stated; work it out from the code."
        )
        prompt = self.load_prompt(language_name=spec.name, task_line=task_line, code=code)
        return self.ask_json(prompt, ExplanationResult, temperature=0.3)