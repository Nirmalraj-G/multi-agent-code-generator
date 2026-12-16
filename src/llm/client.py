import json
import time

import httpx
import ollama

from src.config import settings

MAX_TOKENS = 3072             # stops a runaway answer
REQUEST_TIMEOUT_SECONDS = 300  # stops a hung request


class LLMError(Exception):
    """Raised when the LLM cannot be reached or returns an error."""


_client = ollama.Client(host=settings.ollama_base_url, timeout=REQUEST_TIMEOUT_SECONDS)


def _is_repeat_error(exc: Exception) -> bool:
    return "repeat" in str(exc).lower()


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

    for attempt in (1, 2):
        # On a retry, use a higher temperature so the model does not fall into the same loop.
        current_temperature = temperature if attempt == 1 else min(temperature + 0.4, 1.0)
        try:
            response = _client.chat(
                model=settings.model_name,
                messages=messages,
                options={"temperature": current_temperature, "num_predict": MAX_TOKENS},
                format="json" if json_mode else None,
                keep_alive=settings.keep_alive,
            )
            return response.message.content
        except ollama.ResponseError as exc:
            if attempt == 1 and _is_repeat_error(exc):
                continue  # the model repeated itself: try once more
            raise LLMError(f"Ollama error: {exc}") from exc
        except httpx.TimeoutException as exc:
            raise LLMError(
                "The model took too long to answer. Try a shorter request or a smaller model."
            ) from exc
        except ConnectionError as exc:
            raise LLMError("Cannot reach Ollama. Is the Ollama app running?") from exc

    raise LLMError("The model did not return an answer.")

def check_llm() -> tuple[bool, str]:
    """Is Ollama reachable, and is the configured model installed?"""
    try:
        models = _client.list().models
    except Exception:
        return False, "Cannot reach Ollama. Is the Ollama app running?"
    installed = {m.model for m in models if m.model}
    if settings.model_name not in installed:
        return False, (
            f"The model '{settings.model_name}' is not installed. "
            f"Run: ollama pull {settings.model_name}"
        )
    return True, ""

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
    print("Parsed OK:", json.loads(reply))