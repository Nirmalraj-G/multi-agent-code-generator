import json
import re

_FENCE_RE = re.compile(r"```[a-zA-Z0-9_+#.-]*[ \t]*\r?\n(.*?)```", re.DOTALL)


def strip_code_fences(text: str) -> str:
    """Return just the code from an LLM reply that may contain ``` fences."""
    text = (text or "").strip()

    blocks = _FENCE_RE.findall(text)
    if blocks:
        return max(blocks, key=len).strip()  # if several blocks, take the longest

    # Unclosed fence: drop everything up to the opening fence line
    idx = text.find("```")
    if idx != -1:
        rest = text[idx + 3:]
        rest = rest.split("\n", 1)[1] if "\n" in rest else ""
        return rest.replace("```", "").strip()

    return text


def extract_json(text: str) -> dict:
    """Parse a JSON object from LLM output, tolerating fences and extra text."""
    text = (text or "").strip()

    candidates = [text]
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data

    raise ValueError("No valid JSON object found in the model output")