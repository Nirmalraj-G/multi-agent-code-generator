import json
import sys

import requests

BASE = "http://127.0.0.1:8000"


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


def call_streaming(path: str, payload: dict) -> dict:
    """POST with ?stream=true, print the events as they arrive, return the final result."""
    result: dict = {}
    with requests.post(
        BASE + path, params={"stream": "true"}, json=payload, stream=True, timeout=900
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            item = json.loads(line)
            if item["type"] == "event":
                print(">>", item["text"])
            elif item["type"] == "result":
                result = item["data"]
            elif item["type"] == "error":
                print("ERROR:", item["message"])
    return result


def show_result(result: dict) -> None:
    print(f"STATUS : {result.get('status')}")
    print(f"MESSAGE: {result.get('message')}")
    if result.get("code"):
        print("\n--- code ---")
        print(result["code"])
    tests = result.get("tests") or []
    if tests:
        passed = sum(t["passed"] for t in tests)
        print(f"\n--- tests: {passed}/{len(tests)} passed ---")


try:
    health = requests.get(f"{BASE}/health", timeout=60).json()
except requests.ConnectionError:
    sys.exit("The server is not running. Start it in another terminal with:\n"
             "  uv run uvicorn src.api.main:app --port 8000")

show("1. Health")
print(json.dumps(health, indent=2))
print("languages:", requests.get(f"{BASE}/languages").json())

show("2. Generate (live progress)")
result = call_streaming(
    "/generate",
    {"request": "Write a program that reads an integer n and prints Even if n is even, otherwise Odd",
     "language": "python"},
)
show_result(result)
session_id = result.get("session_id")

if session_id:
    show("3. Follow-up (live progress)")
    result = call_streaming(
        f"/sessions/{session_id}/follow-up",
        {"change": "If n is negative, print Negative instead of Even or Odd"},
    )
    show_result(result)

    show("4. History")
    for item in requests.get(f"{BASE}/sessions").json():
        print(f"session {item['id']}: {item['title']!r} ({item['version_count']} version(s))")
    detail = requests.get(f"{BASE}/sessions/{session_id}").json()
    for v in detail["versions"]:
        passed = sum(t["passed"] for t in v["tests"])
        print(f"  version {v['number']} | {v['kind']} | {v['status']} | tests {passed}/{len(v['tests'])}")

    show("5. Undo")
    print(requests.post(f"{BASE}/sessions/{session_id}/undo").json()["current_version"],
          "is now the current version")

show("6. Convert Python to JavaScript")
result = call_streaming(
    "/convert",
    {"code": "numbers = list(map(int, input().split()))\nprint(' '.join(map(str, sorted(set(numbers)))))\n",
     "source_language": "python", "target_language": "javascript"},
)
show_result(result)

show("7. Explain pasted code")
explained = requests.post(
    f"{BASE}/explain",
    json={"code": "def fib(n):\n    return n if n < 2 else fib(n - 1) + fib(n - 2)\n", "language": "python"},
    timeout=300,
).json()
print(explained["explanation"]["markdown"] if explained["explanation"] else explained["message"])

show("8. Debug pasted code (it crashes)")
result = call_streaming("/debug", {"code": "words = input().split()\nprint(words[3])\n",
                                   "language": "python", "sample_input": "hello world"})
show_result(result)

show("9. Error cases")
print("GET /sessions/99999     ->", requests.get(f"{BASE}/sessions/99999").status_code, "(expected 404)")
print("POST /generate (empty)  ->",
      requests.post(f"{BASE}/generate", json={"request": "", "language": "python"}).status_code,
      "(expected 422)")
cobol = requests.post(f"{BASE}/generate",
                      json={"request": "write a prime checker", "language": "cobol"}).json()
print("POST /generate (cobol)  ->", cobol["status"], "|", cobol["message"])
vague = requests.post(f"{BASE}/generate", json={"request": "make a program", "language": "python"},
                      timeout=300).json()
print("POST /generate (vague)  ->", vague["status"], "|", vague["message"])