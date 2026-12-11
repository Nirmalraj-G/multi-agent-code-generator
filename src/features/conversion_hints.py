"""Known behaviour differences between languages, added to the conversion prompts."""

import re

# Python source: floor division (//), divmod(), or the % operator between two operands.
_PY_FLOOR_OPS = re.compile(r"//|divmod\(|[\w)\]]\s*%\s*[\w(\-]")
# C-family source: / or % between two operands.
_C_ARITHMETIC = re.compile(r"[\w)\]]\s*[/%]\s*[\w(\-]")
_PY_INT_READ = re.compile(r"\bint\(")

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

    if source in C_FAMILY and _C_ARITHMETIC.search(code):
        if target == "python":
            hints.append(_TRUNC_FOR_PYTHON)
        elif target == "javascript":
            hints.append(_TRUNC_FOR_JS)

    return "\n".join(hints)