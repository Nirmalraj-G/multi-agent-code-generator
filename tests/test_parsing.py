import pytest

from src.utils.parsing import extract_json, strip_code_fences


def test_strip_fences_with_language():
    assert strip_code_fences("```python\nprint('hi')\n```") == "print('hi')"


def test_strip_fences_ignores_chatter():
    text = "Here is the code:\n```java\nclass Main {}\n```\nHope it helps!"
    assert strip_code_fences(text) == "class Main {}"


def test_no_fences_returns_text():
    assert strip_code_fences("  print(1)  ") == "print(1)"


def test_unclosed_fence():
    assert strip_code_fences("```python\nprint(1)") == "print(1)"


def test_extract_json_plain():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_fenced():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_extract_json_with_chatter():
    assert extract_json('Sure! {"a": 1} Done.') == {"a": 1}


def test_extract_json_invalid():
    with pytest.raises(ValueError):
        extract_json("no json here")