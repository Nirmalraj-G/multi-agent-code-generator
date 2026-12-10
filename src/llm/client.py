import json
import time

import ollama

from src.config import settings


class LLMError(Exception):
    """Raised when the LLM cannot be reached or returns an error."""


_client = ollama.Client(host=settings.ollama_base_url)


def chat(
    prompt: str,
    system: str | None = None,
    temperature: float = 0.2,
    json_mode: bool = False,
) -> str:
    """Send one prompt to the model and return its text reply."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    try:
        response = _client.chat(
            model=settings.model_name,
            messages=messages,
            options={"temperature": temperature},
            format="json" if json_mode else None,
        )
    except ConnectionError as exc:
        raise LLMError(
            "Cannot reach Ollama. Is the Ollama app running?"
        ) from exc
    except ollama.ResponseError as exc:
        raise LLMError(f"Ollama error: {exc}") from exc

    return response.message.content


if __name__ == "__main__":
    # Quick manual test: run with  uv run python -m src.llm.client
    print(f"Model: {settings.model_name}\n")

    print("--- Test 1: plain code generation ---")
    start = time.time()
    reply = chat(
        "Write a Python function is_prime(n) that returns True if n is prime. "
        "Return only the code.",
        system="You are an expert programmer.",
    )
    print(reply)
    print(f"\n(took {time.time() - start:.1f}s)\n")

    print("--- Test 2: JSON output ---")
    reply = chat(
        'Return a JSON object with keys "language" and "task" describing this '
        'request: "write a bubble sort in Java".',
        json_mode=True,
    )
    print(reply)
    data = json.loads(reply)
    print("Parsed OK:", data)