from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from src.llm.client import chat
from src.utils.logger import get_logger
from src.utils.parsing import extract_json

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "llm" / "prompts"

T = TypeVar("T", bound=BaseModel)


class AgentError(Exception):
    """Raised when an agent cannot produce a usable result."""


class BaseAgent:
    name = "base_agent"
    prompt_file = ""
    system_prompt = "You are an expert software engineer."

    def __init__(self) -> None:
        self.log = get_logger(self.name)

    def load_prompt(self, **values: object) -> str:
        """Read the prompt template and fill in the {{placeholders}}."""
        text = (PROMPTS_DIR / self.prompt_file).read_text(encoding="utf-8")
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text

    def ask_text(self, prompt: str, temperature: float = 0.2) -> str:
        self.log.info("calling LLM (text)")
        return chat(prompt, system=self.system_prompt, temperature=temperature)

    def ask_json(
        self,
        prompt: str,
        schema: type[T],
        temperature: float = 0.1,
        retries: int = 2,
    ) -> T:
        """Ask for JSON, validate it with Pydantic, and retry if it is invalid."""
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            self.log.info("calling LLM (json), attempt %d", attempt + 1)
            raw = chat(
                prompt,
                system=self.system_prompt,
                temperature=temperature,
                json_mode=True,
            )
            try:
                return schema.model_validate(extract_json(raw))
            except ValueError as exc:  # includes pydantic ValidationError
                last_error = exc
                self.log.warning("invalid JSON from model: %s", exc)
                prompt += (
                    "\n\nYour previous reply was not valid. Reply again with ONLY "
                    "a valid JSON object in the exact format requested."
                )
        raise AgentError(
            f"{self.name} could not get valid JSON after {retries + 1} attempts: {last_error}"
        )