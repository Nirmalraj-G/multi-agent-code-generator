"""Checks on text typed by the user. They run before any LLM call."""

import re
import unicodedata
from dataclasses import dataclass

MAX_REQUEST_CHARS = 4000
MIN_REQUEST_CHARS = 5
MIN_LETTERS = 3

HARMFUL_MESSAGE = (
    "This request looks like it asks for harmful software, which this tool does not create."
)

_MALWARE_TERMS = r"(?:computer virus|virus|worm|trojan|rootkit|botnet|spyware|malware)(?:es|s)?"
_CREATE_VERBS = r"(?:write|create|build|make|develop|generate)"

# Conservative on purpose: each pattern must clearly ask for harmful software to be CREATED,
# so that normal requests ("a password strength checker", "simulate how a virus spreads")
# are not refused. This is a second layer of defence; the sandbox is the first.
_HARMFUL_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        r"\bransomware\b",
        r"\bkey ?logger\b",
        r"\breverse shell\b",
        r"\bddos\b",
        r"\bdenial[- ]of[- ]service\b",
        (
            rf"\b{_CREATE_VERBS}\s+(?:me\s+)?(?:an?\s+|some\s+)?(?:[\w-]+\s+){{0,2}}"
            rf"{_MALWARE_TERMS}\b(?!\s+(?:scanner|detector|detection|checker|signatures?))"
        ),
        r"\b(?:steal|harvest|exfiltrate)\w*\b.{0,40}\b(?:passwords?|credentials?|cookies|tokens|credit cards?)\b",
        r"\bcrack\w*\s+(?:[\w-]+\s+){0,2}passwords?\b",
        rf"\b{_CREATE_VERBS}\b.{{0,30}}\bphishing\b",
        r"\b(?:delete|wipe|erase|destroy)\w*\s+(?:all|every)\s+(?:the\s+)?files?\b.{0,40}\b(?:computer|system|disk|drive|machine|pc)\b",
    )
]

_LANGS = r"(?:python|java|javascript|js|c\+\+|cpp|c)"

# "make a program", "hi generate python code": the user wants code but has not said what it should do
_GENERIC_REQUEST = re.compile(
    r"^(?:(?:hi|hii|hello|hey)[\s,!.]*)?"
    r"(?:please[\s,]+)?(?:(?:can|could) you[\s,]+(?:please[\s,]+)?)?"
    r"(?:generate|write|create|make|build|give me|code)\s+(?:me\s+)?(?:(?:some|a|an|the)\s+)?"
    rf"(?:{_LANGS}\s+)?(?:code|program|script|function|app|application)"
    rf"(?:\s+(?:in|using)\s+{_LANGS})?[\s.!?]*$"
)

@dataclass(frozen=True)
class CheckResult:
    ok: bool
    status: str = "ok"  # ok | needs_clarification | invalid
    message: str = ""


def clean_text(text: str | None) -> str:
    """Normalise line breaks and remove control characters (such as NUL)."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")
    return text.strip()


def count_letters(text: str) -> int:
    return sum(1 for ch in text if ch.isalpha())


def check_harmful(text: str | None) -> CheckResult:
    """Refuse requests that clearly ask for harmful software."""
    normalized = " ".join(unicodedata.normalize("NFKC", text or "").lower().split())
    for pattern in _HARMFUL_PATTERNS:
        if pattern.search(normalized):
            return CheckResult(False, "invalid", HARMFUL_MESSAGE)
    return CheckResult(True)


def check_request(text: str | None, max_chars: int = MAX_REQUEST_CHARS) -> CheckResult:
    """Cheap checks on a programming request (no LLM, no Docker)."""
    cleaned = clean_text(text)
    if len(cleaned) < MIN_REQUEST_CHARS or count_letters(cleaned) < MIN_LETTERS:
        return CheckResult(
            False,
            "needs_clarification",
            "Please describe what the program should do, in a few words.",
        )
    if len(cleaned) > max_chars:
        return CheckResult(
            False, "invalid", f"The request is too long (limit {max_chars} characters)."
        )
    harmful = check_harmful(cleaned)
    if not harmful.ok:
        return harmful
    normalized = " ".join(unicodedata.normalize("NFKC", cleaned).lower().split())
    if _GENERIC_REQUEST.match(normalized):
        return CheckResult(
            False,
            "needs_clarification",
            "What should the program do? For example: “read a number and print whether it is prime”.",
        )
    return CheckResult(True)