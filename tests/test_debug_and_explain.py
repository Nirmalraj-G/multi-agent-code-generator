import pytest

from src.agents.debugging_agent import parse_debug_reply
from src.agents.explanation_agent import ExplanationResult


def test_parse_splits_diagnosis_and_code():
    reply = "DIAGNOSIS: n = 1 was not handled; added a check.\n```python\nprint(1)\n```"
    diagnosis, code = parse_debug_reply(reply)
    assert diagnosis.startswith("n = 1 was not handled")
    assert code == "print(1)"


def test_parse_ignores_chatter_around_the_answer():
    reply = "Sure!\nDIAGNOSIS: fixed.\n```python\nx = 1\n```\nHope this helps"
    diagnosis, code = parse_debug_reply(reply)
    assert diagnosis == "fixed."
    assert code == "x = 1"


def test_parse_without_code_returns_empty_code():
    _, code = parse_debug_reply("I could not fix it")
    assert code == ""


def test_explanation_fills_defaults():
    result = ExplanationResult.model_validate(
        {"overview": "Checks primes.", "time_complexity": None}
    )
    assert result.time_complexity == "unknown"
    assert result.steps == []


def test_explanation_coerces_lists():
    result = ExplanationResult.model_validate(
        {"overview": "x", "steps": "just one step", "optimization_suggestions": None}
    )
    assert result.steps == ["just one step"]
    assert result.optimization_suggestions == []


def test_explanation_markdown_contains_complexity():
    result = ExplanationResult.model_validate(
        {"overview": "Checks primes.", "steps": ["a", "b"], "time_complexity": "O(sqrt n)"}
    )
    markdown = result.to_markdown()
    assert "O(sqrt n)" in markdown and "1. a" in markdown


def test_empty_explanation_is_rejected():
    with pytest.raises(ValueError):
        ExplanationResult.model_validate({})