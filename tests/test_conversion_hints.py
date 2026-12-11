from src.features.conversion_hints import hints_for


def test_floor_division_hint_for_cpp():
    text = hints_for("python", "cpp", "print(a // b, a % b)")
    assert "floor_div" in text and "long long" in text


def test_floor_division_hint_for_java():
    assert "Math.floorDiv" in hints_for("python", "java", "x = a // b")


def test_floor_division_hint_for_javascript():
    assert "Math.floor" in hints_for("python", "javascript", "print(a % b)")


def test_percent_string_formatting_is_not_arithmetic():
    assert "floor" not in hints_for("python", "cpp", 'print("%d" % n)')


def test_empty_split_hint_for_javascript():
    assert "trim" in hints_for("python", "javascript", "nums = input().split()")


def test_no_hints_when_nothing_applies():
    assert hints_for("python", "cpp", "print('hello')") == ""


def test_truncating_division_hint_for_python_target():
    assert "trunc_div" in hints_for("cpp", "python", "int q = a / b;")


def test_trunc_hint_for_javascript_target():
    assert "Math.trunc" in hints_for("java", "javascript", "int q = a / b;")