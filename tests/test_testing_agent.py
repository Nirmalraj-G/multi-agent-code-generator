from src.agents.code_reviewer import ReviewResult
from src.agents.testing_agent import Scenario, outputs_match


def test_trailing_whitespace_is_ignored():
    assert outputs_match("Yes\n", "Yes")
    assert outputs_match("1 \n2\n\n", "1\n2")


def test_matching_is_case_sensitive():
    assert not outputs_match("yes", "Yes")


def test_different_output_fails():
    assert not outputs_match("No", "Yes")


def test_scenario_input_gets_trailing_newline():
    assert Scenario(input="17", expected_output="Yes").input == "17\n"


def test_scenario_accepts_numbers():
    s = Scenario(input=5, expected_output=120)
    assert s.input == "5\n" and s.expected_output == "120"


def test_review_severity_aliases():
    review = ReviewResult.model_validate(
        {"issues": [{"severity": "High", "description": "bug"}]}
    )
    assert review.issues[0].severity == "critical"
    assert review.needs_revision


def test_minor_issues_do_not_require_revision():
    review = ReviewResult.model_validate(
        {"issues": [{"severity": "minor", "description": "style"}]}
    )
    assert not review.needs_revision
    


def test_docker_failure_is_recognized():
    from src.sandbox.executor import _docker_failed

    msg = "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine"
    assert _docker_failed(msg)
    assert _docker_failed("Cannot connect to the Docker daemon at unix:///var/run/docker.sock")
    assert not _docker_failed("ZeroDivisionError: division by zero")
    


def test_docker_desktop_messages_are_recognized():
    from src.sandbox.executor import _docker_failed

    assert _docker_failed("Docker Desktop is manually paused. Unpause it to continue.")