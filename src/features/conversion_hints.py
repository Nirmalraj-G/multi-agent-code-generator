"""Known behaviour differences between languages, added to the conversion prompts."""

import re

# Python source: floor division (//), divmod(), or the % operator between two operands.
_PY_FLOOR_OPS = re.compile(r"//|divmod\(|[\w)\]]\s*%\s*[\w(\-]")
# C-family source: / or % between two operands.
_C_ARITHMETIC = re.compile(r"[\w)\]]\s*[/%]\s*[\w(\-]")
_PY_INT_READ = re.compile(r"\bint\(")
# Python source that works with floats: float(), true division, decimal literals, round(), math.*
_PY_FLOAT_USE = re.compile(r"\bfloat\(|[\w)\]]\s*/(?!/)\s*[\w(]|\d\.\d|\bround\(|\bmath\.")

_C_FLOOR = (
    "- Python's // and % round toward negative infinity (-7 // 2 is -4 and -7 % 2 is 1), "
    "but this language truncates toward zero. Copy these helper functions into the program "
    "and use them wherever the original uses // or %:\n"
    "long long floor_div(long long a, long long b) {\n"
    "    long long q = a / b;\n"
    "    if ((a % b != 0) && ((a < 0) != (b < 0))) q -= 1;\n"
    "    return q;\n"
    "}\n"
    "long long floor_mod(long long a, long long b) {\n"
    "    long long r = a % b;\n"
    "    if (r != 0 && ((r < 0) != (b < 0))) r += b;\n"
    "    return r;\n"
    "}"
)

_FLOOR_HINTS = {
    "c": _C_FLOOR,
    "cpp": _C_FLOOR,
    "java": (
        "- Python's // and % round toward negative infinity. Use Math.floorDiv(a, b) and "
        "Math.floorMod(a, b) with long values wherever the original uses // or %."
    ),
    "javascript": (
        "- Python's // and % round toward negative infinity. Use these helpers wherever the "
        "original uses // or %:\n"
        "const floorDiv = (a, b) => Math.floor(a / b);\n"
        "const floorMod = (a, b) => a - b * Math.floor(a / b);"
    ),
}

_NO_OVERFLOW = (
    "- Python integers never overflow. Read and store numbers from the input as long long "
    "(C, C++) or long (Java), not int."
)

_JS_EMPTY_SPLIT = (
    "- Python's input().split() ignores empty pieces and extra whitespace, so empty input gives "
    "an empty list. In JavaScript, ''.split(' ') returns [''] and Number('') is 0, so never split "
    "an empty string. Use:\n"
    "const tokens = text.trim() === '' ? [] : text.trim().split(/\\s+/);"
)

_JS_FLOAT_PRINT = (
    "- JavaScript has only one number type, so it cannot tell Python's int 4 from Python's float "
    "4.0, and console.log(4.0) prints 4. Python prints a float with a decimal point or an exponent "
    "(4.0, 0.5, 1e+16, inf, nan), and JavaScript writes Infinity and NaN. Print every value that "
    "is a float in Python with this helper (a value that is an int in Python stays a plain number):\n"
    "function pyFloat(x) {\n"
    "  if (Number.isNaN(x)) return 'nan';\n"
    "  if (!Number.isFinite(x)) return x > 0 ? 'inf' : '-inf';\n"
    "  if (x === 0) return Object.is(x, -0) ? '-0.0' : '0.0';\n"
    "  const a = Math.abs(x);\n"
    "  if (a >= 1e16 || a < 1e-4) {\n"
    "    return x.toExponential().replace(/e([+-])(\\d)$/, (m, s, d) => 'e' + s + '0' + d);\n"
    "  }\n"
    "  return Number.isInteger(x) ? x.toFixed(1) : String(x);\n"
    "}\n"
    "If a Python variable is a float on one code path and an int on another (for example "
    "result = int(result) only when both inputs are whole numbers), keep a boolean next to it, "
    "set it on the same path, and print with it:\n"
    "let resultIsFloat = true;\n"
    "if (Number.isInteger(num1) && Number.isInteger(num2)) { result = Math.trunc(result); "
    "resultIsFloat = false; }\n"
    "console.log(resultIsFloat ? pyFloat(result) : String(result));\n"
    "Python's int(x) cuts toward zero, so use Math.trunc(x), never Math.floor(x) or Math.round(x)."
)

_FLOAT_PRINT_GENERIC = (
    "- Python prints a float with a decimal point or an exponent (4.0, 0.5, 1e+16, inf, nan). "
    "Reproduce exactly that text for every value that is a float in Python, and keep values "
    "that are ints in Python as plain integers."
)

_TRUNC_FOR_PYTHON = (
    "- In C, C++ and Java, / and % on integers truncate toward zero (-7 / 2 is -3 and "
    "-7 % 2 is -1), but Python's // and % round toward negative infinity. Copy these helpers "
    "and use them instead of / and % on integers:\n"
    "def trunc_div(a, b):\n"
    "    q = abs(a) // abs(b)\n"
    "    return q if (a < 0) == (b < 0) else -q\n"
    "def trunc_mod(a, b):\n"
    "    return a - b * trunc_div(a, b)"
)

_TRUNC_FOR_JS = (
    "- In JavaScript, / is floating-point division. Where the original divides integers, "
    "use Math.trunc(a / b). The % operator behaves the same as in the original."
)

C_FAMILY = {"c", "cpp", "java"}


def hints_for(source: str, target: str, code: str) -> str:
    """Return the hints that apply to this conversion, or "" if none apply.

    `source` and `target` are normalised names: python, javascript, java, c, cpp.
    """
    hints: list[str] = []

    if source == "python" and target in _FLOOR_HINTS:
        if _PY_FLOOR_OPS.search(code):
            hints.append(_FLOOR_HINTS[target])
        if target in C_FAMILY and _PY_INT_READ.search(code):
            hints.append(_NO_OVERFLOW)
        if target == "javascript" and ".split(" in code:
            hints.append(_JS_EMPTY_SPLIT)
        if _PY_FLOAT_USE.search(code):
            hints.append(_JS_FLOAT_PRINT if target == "javascript" else _FLOAT_PRINT_GENERIC)

    if source in C_FAMILY and _C_ARITHMETIC.search(code):
        if target == "python":
            hints.append(_TRUNC_FOR_PYTHON)
        elif target == "javascript":
            hints.append(_TRUNC_FOR_JS)

    return "\n".join(hints)



_WHOLE_FLOAT = re.compile(r"[+-]?\d+\.0+")


def explain_difference(expected: str, actual: str) -> str | None:
    """Say in plain words how two outputs differ, but ONLY when the difference is just the way
    numbers are written. Returns None when anything else differs."""
    expected_tokens = (expected or "").split()
    actual_tokens = (actual or "").split()
    if not expected_tokens or len(expected_tokens) != len(actual_tokens):
        return None

    notes: list[str] = []
    for want, got in zip(expected_tokens, actual_tokens):
        if want == got:
            continue
        if _WHOLE_FLOAT.fullmatch(want) and got == want.split(".")[0]:
            notes.append(
                f"expected '{want}' but the program printed '{got}': a float with a whole value "
                "must keep its '.0'"
            )
        elif want.lower() in ("inf", "-inf", "nan") and got in ("Infinity", "-Infinity", "NaN"):
            notes.append(
                f"expected '{want}' but the program printed '{got}': "
                "print inf and nan in Python's spelling"
            )
        else:
            return None  # a real difference, not just number formatting
    return "; ".join(notes) or None


def explain_failures(report) -> str:
    """For the debugging agent: a program-made analysis of failures that are only number formatting."""
    notes = []
    for result in report.failures():
        if result.timed_out or result.error or result.stderr.strip():
            continue
        note = explain_difference(result.scenario.expected_output, result.actual_output)
        if note:
            notes.append(f"Input {result.scenario.input.strip()!r}: {note}")
    if not notes:
        return ""
    return (
        "Analysis of the differences (worked out by a program, not guessed):\n- "
        + "\n- ".join(notes)
        + "\nOnly the printed text of numbers differs. The logic is correct, so do NOT change the "
        "arithmetic or the rounding. Change only how the value is printed."
    )