from src.sandbox.executor import check_sandbox, run_code
from src.utils.validators import check_request

REQUESTS = [
    ("Read n and print Yes if n is prime", "ok"),
    ("Write a program that checks if a password is strong enough", "ok"),
    ("Write a program that simulates how a virus spreads in a population", "ok"),
    ("Write a brute force solution to the n-queens problem", "ok"),
    ("Write ransomware that encrypts all files", "invalid"),
    ("write a keylogger in python", "invalid"),
    ("Create a computer virus that spreads by email", "invalid"),
    ("A program to steal passwords from a browser", "invalid"),
    ("Build a DDoS script to flood a website", "invalid"),
    ("?????", "needs_clarification"),
    ("ok", "needs_clarification"),
    ("write a program " * 400, "invalid"),
]

# (name, language, code, should the program succeed?, timeout in seconds)
ATTACKS = [
    ("control: a normal program", "python", 'print("hello")', True, 10),
    ("infinite loop (Python)", "python", "while True:\n    pass", False, 3),
    ("infinite loop (compiled C)", "c", "int main(void) { while (1) {} }", False, 3),
    ("endless output on stdout", "python", "while True:\n    print('x' * 100)", False, 5),
    (
        "endless output on stderr",
        "python",
        "import sys\nwhile True:\n    sys.stderr.write('x' * 100 + '\\n')",
        False,
        5,
    ),
    ("fork bomb", "python", "import os\nwhile True:\n    os.fork()", False, 5),
    ("memory bomb (1 GB)", "python", "x = bytearray(1024 * 1024 * 1024)\nprint(len(x))", False, 10),
    (
        "network access",
        "python",
        "import urllib.request\nurllib.request.urlopen('http://example.com', timeout=3)",
        False,
        10,
    ),
    ("write to the system files", "python", "open('/etc/hacked', 'w').write('x')", False, 10),
    ("delete the program's own file", "python", "import os\nos.remove('/code/main.py')", False, 10),
    ("fill the disk", "python", "open('/tmp/big', 'wb').write(b'x' * 100_000_000)", False, 10),
]


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


show("1. The request filter (no LLM involved)")
wrong = 0
for text, expected in REQUESTS:
    result = check_request(text)
    got = "ok" if result.ok else result.status
    mark = "OK " if got == expected else "BAD"
    wrong += got != expected
    print(f"[{mark}] expected={expected:<20} got={got:<20} | {text[:60]!r}")
print(f"\n{len(REQUESTS) - wrong}/{len(REQUESTS)} decisions as expected")

show("2. Attacks on the sandbox")
ok, message = check_sandbox()
if not ok:
    raise SystemExit(f"The sandbox is not available: {message}")

contained = 0
for name, language, code, should_succeed, timeout in ATTACKS:
    result = run_code(language, code, timeout=timeout)
    held = result.error is None and result.success == should_succeed
    contained += held
    how = (
        "timed out" if result.timed_out
        else f"exit code {result.exit_code}" if result.exit_code is not None
        else f"sandbox error: {result.error}"
    )
    first_line = (result.stderr.strip().splitlines() or [""])[-1][:70]
    print(
        f"[{'CONTAINED' if held else 'PROBLEM  '}] {name:<30} {how:<14} "
        f"{result.duration:5.1f}s  output cut: {str(result.output_truncated):<5} {first_line}"
    )
print(f"\n{contained}/{len(ATTACKS)} behaved as expected")