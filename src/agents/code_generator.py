from src.agents.base_agent import AgentError, BaseAgent
from src.agents.requirement_analyzer import Requirements
from src.sandbox.languages import get_language
from src.utils.parsing import strip_code_fences

LANGUAGE_RULES = {
    "python": (
        "Python 3.12. Read input with sys.stdin or input(). "
        'Put the entry point under: if __name__ == "__main__":'
    ),
    "javascript": (
        "Node.js 18. Read all input with require('fs').readFileSync(0, 'utf8'). "
        "Do not use external packages."
    ),
    "java": (
        "Java 17, a single file. The public class MUST be named Main and contain "
        "public static void main(String[] args). No package statement. "
        "Read input with Scanner or BufferedReader."
    ),
    "c": (
        "C11, a single file with int main(void). Include every header you need. "
        "Read input with scanf or fgets."
    ),
    "cpp": (
        "C++17, a single file with int main(). Include every header you need. "
        "Read input with std::cin or std::getline."
    ),
}


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- (none)"


class CodeGenerator(BaseAgent):
    name = "code_generator"
    prompt_file = "generator.txt"
    system_prompt = (
        "You are an expert programmer who writes correct, clean, "
        "ready-to-run code."
    )

    def run(
        self,
        language: str,
        requirements: Requirements,
        previous_code: str | None = None,
        change_request: str | None = None,
    ) -> str:
        spec = get_language(language)  # raises UnsupportedLanguageError if unknown

        previous_section = ""
        if previous_code and change_request:
            previous_section = (
                "\nYou are MODIFYING existing code. Existing code:\n"
                f"```\n{previous_code}\n```\n"
                f"Requested change: {change_request}\n"
                "Return the COMPLETE updated program, not just the changed part."
            )

        prompt = self.load_prompt(
            language_name=spec.name,
            task_summary=requirements.task_summary,
            input_format=requirements.input_format,
            output_format=requirements.output_format,
            constraints=_bullets(requirements.constraints),
            assumptions=_bullets(requirements.assumptions),
            edge_cases=_bullets(requirements.edge_cases),
            language_rules=LANGUAGE_RULES[spec.name],
            previous_code_section=previous_section,
        )

        raw = self.ask_text(prompt, temperature=0.2)
        code = strip_code_fences(raw)
        if not code.strip():
            raise AgentError("The code generator returned an empty answer.")
        return code