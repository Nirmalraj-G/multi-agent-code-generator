import time

import ollama

from src.config import settings

client = ollama.Client(host=settings.ollama_base_url)
PROMPT = "Write a Python function that checks whether a number is prime. Return only the code."


def run(label: str) -> None:
    start = time.time()
    reply = client.chat(
        model=settings.model_name,
        messages=[{"role": "user", "content": PROMPT}],
        options={"temperature": 0.2, "num_predict": 200},
        keep_alive=settings.keep_alive,
    )
    wall = time.time() - start
    tokens = reply.eval_count or 0
    generating = (reply.eval_duration or 1) / 1e9
    loading = (reply.load_duration or 0) / 1e9
    reading = (reply.prompt_eval_duration or 0) / 1e9
    print(
        f"{label}: total {wall:.1f}s | model load {loading:.1f}s | reading prompt {reading:.1f}s | "
        f"{tokens} tokens in {generating:.1f}s = {tokens / generating:.1f} tokens/s"
    )


print(f"Model: {settings.model_name}\n")
run("run 1 (may include model loading)")
run("run 2 (warm)")
run("run 3 (warm)")

print("\nWhere is the model loaded?")
for model in client.ps().models:
    total = model.size or 0
    on_gpu = model.size_vram or 0
    share = 100 * on_gpu / total if total else 0
    print(f"  {model.model}: {total / 1e9:.1f} GB in total, {on_gpu / 1e9:.1f} GB on the GPU ({share:.0f}% GPU)")