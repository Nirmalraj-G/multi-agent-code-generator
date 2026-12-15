"""Small helpers for the Streamlit UI. They contain no Streamlit code, so they can be tested."""

LANGUAGE_LABELS = {
    "python": "Python",
    "javascript": "JavaScript",
    "java": "Java",
    "c": "C",
    "cpp": "C++",
}

FILENAMES = {
    "python": "main.py",
    "javascript": "main.js",
    "java": "Main.java",
    "c": "main.c",
    "cpp": "main.cpp",
}

# Versions that belong to the "change my program" chain
CHAIN_KINDS = ("generate", "follow_up")
CHAIN_STATUSES = ("passed", "unverified")

_STATUS_STYLES = {
    "passed": ("success", "Done"),
    "verified": ("success", "Verified"),
    "fixed": ("success", "Fixed"),
    "ok": ("success", "OK"),
    "failed": ("error", "Not solved"),
    "error": ("error", "Error"),
    "needs_clarification": ("info", "More details needed"),
    "no_problem": ("info", "Nothing to fix"),
    "invalid": ("warning", "Request not accepted"),
    "unverified": ("warning", "Not verified"),
}


def language_label(language: str) -> str:
    return LANGUAGE_LABELS.get(language, language)


def filename_for(language: str) -> str:
    return FILENAMES.get(language, "code.txt")


def status_style(status: str | None) -> tuple[str, str]:
    """(Streamlit message type, short title) for a status returned by the backend."""
    return _STATUS_STYLES.get(status or "", ("info", status or "Unknown"))


def show_text(text: str | None, limit: int = 60) -> str:
    """One-line version of program input or output for tables."""
    cleaned = (text or "").strip("\n")
    if not cleaned.strip():
        return "(empty)"
    flat = cleaned.replace("\n", " ⏎ ")
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _actual_text(test: dict) -> str:
    if test.get("timed_out"):
        return "(timed out)"
    stderr = (test.get("stderr") or "").strip()
    actual = test.get("actual_output") or ""
    if stderr and not actual.strip():
        return "error: " + show_text(stderr.splitlines()[0])
    return show_text(actual)


def results_table(tests: list[dict]) -> list[dict]:
    """Rows for the test results table."""
    return [
        {
            "Result": "✅ pass" if t.get("passed") else "❌ fail",
            "Test": t.get("name", ""),
            "Input": show_text(t.get("input")),
            "Expected": show_text(t.get("expected_output")),
            "Actual": _actual_text(t),
        }
        for t in tests
    ]


def summarize_results(tests: list[dict]) -> str:
    if not tests:
        return "No tests"
    passed = sum(1 for t in tests if t.get("passed"))
    return f"{passed}/{len(tests)} tests passed"


def chain_versions(versions: list[dict]) -> list[dict]:
    """Versions that count as the program's working history (not undone, not failed)."""
    return [
        v
        for v in versions
        if v.get("is_active", True)
        and v.get("kind") in CHAIN_KINDS
        and v.get("status") in CHAIN_STATUSES
    ]


def default_version(versions: list[dict], preferred_id: int | None = None) -> dict | None:
    """The version to show: the preferred one, else the latest working one, else the last."""
    if not versions:
        return None
    if preferred_id is not None:
        for version in versions:
            if version.get("id") == preferred_id:
                return version
    chain = chain_versions(versions)
    return chain[-1] if chain else versions[-1]


def version_label(version: dict) -> str:
    kind = str(version.get("kind", "")).replace("_", "-")
    return f"Version {version.get('number')} · {kind} · {version.get('status')}"