from dataclasses import dataclass


class UnsupportedLanguageError(ValueError):
    """Raised when the requested language is not supported."""


@dataclass(frozen=True)
class LanguageSpec:
    name: str
    filename: str
    compile_cmd: str | None
    run_cmd: str


LANGUAGES: dict[str, LanguageSpec] = {
    "python": LanguageSpec("python", "main.py", None, "python3 main.py"),
    "javascript": LanguageSpec("javascript", "main.js", None, "node main.js"),
    # Java: the public class MUST be called Main
    "java": LanguageSpec(
        "java", "Main.java", "javac Main.java", "java -Xmx128m Main"
    ),
    "c": LanguageSpec("c", "main.c", "gcc -O1 -o main main.c -lm", "./main"),
    "cpp": LanguageSpec("cpp", "main.cpp", "g++ -O1 -o main main.cpp", "./main"),
}

ALIASES = {
    "py": "python",
    "python3": "python",
    "js": "javascript",
    "node": "javascript",
    "nodejs": "javascript",
    "c++": "cpp",
}


def normalize_language(name: str) -> str:
    key = (name or "").strip().lower()
    return ALIASES.get(key, key)


def get_language(name: str) -> LanguageSpec:
    key = normalize_language(name)
    if key not in LANGUAGES:
        supported = ", ".join(sorted(LANGUAGES))
        raise UnsupportedLanguageError(
            f"Unsupported language '{name}'. Supported: {supported}"
        )
    return LANGUAGES[key]