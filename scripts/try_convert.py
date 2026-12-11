from src.features.converter import ConversionPipeline

PY_SORT = """numbers = list(map(int, input().split()))
unique_sorted = sorted(set(numbers))
print(" ".join(map(str, unique_sorted)))
"""

PY_DIVMOD = """a, b = map(int, input().split())
print(a // b, a % b)
"""

DEMOS = [
    ("A: Python to JavaScript (sort unique numbers)", "python", "javascript", PY_SORT),
    ("B: Python to C++ (floor division and modulo trap)", "python", "cpp", PY_DIVMOD),
    ("C: same language (should be rejected)", "python", "python", PY_SORT),
]

pipeline = ConversionPipeline()

for title, source, target, code in DEMOS:
    print(f"\n{'=' * 12} {title} {'=' * 12}")
    print(code)
    result = pipeline.convert(source, target, code, on_event=lambda text: print(">>", text))

    print(f"\nSTATUS : {result.status}")
    print(f"MESSAGE: {result.message}")

    if result.code:
        print(f"\n--- converted {result.target_language} code ---")
        print(result.code)

    if result.report:
        print("\n--- comparison with the original program ---")
        for r in result.report.results:
            mark = "SAME" if r.passed else "DIFF"
            line = (
                f"[{mark}] input={r.scenario.input.strip()!r} "
                f"original={r.scenario.expected_output.strip()!r} "
                f"converted={r.actual_output.strip()!r}"
            )
            if r.stderr.strip():
                line += f" error={r.stderr.strip()[:80]!r}"
            print(line)