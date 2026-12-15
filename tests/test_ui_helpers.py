from ui.view_helpers import (
    chain_versions,
    default_version,
    filename_for,
    language_label,
    results_table,
    show_text,
    status_style,
    summarize_results,
    version_label,
)


def version(id, number, kind="generate", status="passed", active=True):
    return {"id": id, "number": number, "kind": kind, "status": status, "is_active": active}


def test_known_statuses_have_a_style():
    for status in ["passed", "verified", "fixed", "failed", "error", "needs_clarification",
                   "invalid", "unverified", "no_problem", "ok"]:
        level, title = status_style(status)
        assert level in {"success", "info", "warning", "error"} and title


def test_unknown_status_falls_back():
    assert status_style("weird") == ("info", "weird")
    assert status_style(None) == ("info", "Unknown")


def test_show_text_flattens_lines():
    assert show_text("a\nb\n") == "a ⏎ b"


def test_show_text_marks_empty_text():
    assert show_text("") == show_text("\n") == show_text(None) == "(empty)"


def test_show_text_shortens_long_text():
    shown = show_text("x" * 200)
    assert len(shown) == 60 and shown.endswith("…")


def test_filename_for():
    assert filename_for("java") == "Main.java"
    assert filename_for("python") == "main.py"
    assert filename_for("cobol") == "code.txt"


def test_language_label():
    assert language_label("cpp") == "C++"
    assert language_label("zig") == "zig"


def test_summarize_results():
    assert summarize_results([]) == "No tests"
    assert summarize_results([{"passed": True}, {"passed": False}]) == "1/2 tests passed"


def test_results_table_marks_pass_and_fail():
    rows = results_table([
        {"name": "a", "input": "1\n", "expected_output": "Yes\n", "actual_output": "Yes\n", "passed": True},
        {"name": "b", "input": "2\n", "expected_output": "No\n", "actual_output": "Yes\n", "passed": False},
    ])
    assert rows[0]["Result"] == "✅ pass" and rows[1]["Result"] == "❌ fail"
    assert rows[1]["Expected"] == "No" and rows[1]["Actual"] == "Yes"


def test_results_table_shows_timeouts_and_errors():
    rows = results_table([
        {"name": "slow", "timed_out": True, "passed": False},
        {"name": "crash", "stderr": "Traceback\nValueError: bad", "actual_output": "", "passed": False},
    ])
    assert rows[0]["Actual"] == "(timed out)"
    assert rows[1]["Actual"].startswith("error:")


def test_chain_versions_keeps_only_active_working_versions():
    versions = [
        version(1, 1),
        version(2, 2, kind="follow_up", status="failed"),
        version(3, 3, kind="follow_up"),
        version(4, 4, kind="follow_up", active=False),
        version(5, 5, kind="convert", status="verified"),
    ]
    assert [v["id"] for v in chain_versions(versions)] == [1, 3]


def test_default_version_prefers_the_selected_one():
    versions = [version(1, 1), version(2, 2, kind="follow_up")]
    assert default_version(versions, preferred_id=1)["id"] == 1


def test_default_version_falls_back_to_the_latest_working_version():
    versions = [version(1, 1), version(2, 2, kind="follow_up"),
                version(3, 3, kind="follow_up", status="failed")]
    assert default_version(versions)["id"] == 2
    assert default_version(versions, preferred_id=999)["id"] == 2


def test_default_version_without_a_working_chain_uses_the_last_version():
    versions = [version(1, 1, status="failed"), version(2, 2, kind="convert", status="verified")]
    assert default_version(versions)["id"] == 2


def test_default_version_of_nothing():
    assert default_version([]) is None


def test_version_label():
    assert version_label(version(1, 2, kind="follow_up")) == "Version 2 · follow-up · passed"