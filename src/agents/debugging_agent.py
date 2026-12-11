import re
from dataclasses import dataclass

from src.agents.base_agent import AgentError, BaseAgent
from src.agents.code_generator import LANGUAGE_RULES
from src.agents.requirement_analyzer import Requirements
from src.sandbox.languages import get_language
from src.utils.parsing import strip_code_fences

MAX_FAILURE_CHARS = 3000


@dataclass
class DebugResult:
    diagnosis: str
    code: str
    changed: bool        # did the code really change? (decided in Python, not by the LLM)
    test_suspect: bool   # the agent thinks the TEST is wrong, not the code


def _normalize(code: str) -> str:
    return "\n".join(line.rstrip() for line in code.strip().splitlines())


def parse_debug_reply(reply: str) -> tuple[str, str]:
    """Split the model's reply into (diagnosis, code)."""
    reply = reply or ""
    fence = reply.find("```")
    head = reply[:fence] if fence != -1 else ""
    match = re.search(r"DIAGNOSIS:\s*(.*)", head, re.DOTALL | re.IGNORECASE)
    diagnosis = (match.group(1) if match else head).strip()
    code = strip_code_fences(reply) if fence != -1 else ""
    return diagnosis, code


class DebuggingAgent(BaseAgent):
    name = "debugging_agent"
    prompt_file = "debugger.txt"
    system_prompt = (
        "You are an expert debugger. You find the root cause of failures "
        "and fix code with minimal, careful changes."
    )

    def run(
        self,
        language: str,
        requirements: Requirements,
        code: str,
        failures_text: str,
        review_notes: str = "",
        previous_attempts: list[str] | None = None,
    ) -> DebugResult:
        spec = get_language(language)
        attempts = previous_attempts or []

        prompt = self.load_prompt(
            language_name=spec.name,
            task_summary=requirements.task_summary,
            input_format=requirements.input_format,
            output_format=requirements.output_format,
            code=code,
            failures=failures_text[:MAX_FAILURE_CHARS],
            review_notes=review_notes or "none",
            previous_attempts="\n".join(f"- {a}" for a in attempts) or "none",
            language_rules=LANGUAGE_RULES[spec.name],
        )

        # After a failed attempt, add a little randomness so the model
        # does not just repeat the same wrong fix.
        temperature = min(0.2 + 0.2 * len(attempts), 0.7)
        raw = self.ask_text(prompt, temperature=temperature)

        diagnosis, new_code = parse_debug_reply(raw)
        if not new_code.strip():
            raise AgentError("The debugging agent did not return any code.")

        result = DebugResult(
            diagnosis=diagnosis or "(no diagnosis given)",
            code=new_code,
            changed=_normalize(new_code) != _normalize(code),
            test_suspect=diagnosis.upper().startswith("TEST_MAY_BE_WRONG"),
        )
        self.log.info("debug result: changed=%s test_suspect=%s", result.changed, result.test_suspect)
        return result