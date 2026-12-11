import subprocess

from src.sandbox import executor


def _fake_docker(returncode: int, stderr: str, stdout: str = ""):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args, returncode, stdout=stdout, stderr=stderr
        )

    return fake_run


def test_run_code_reports_paused_docker(monkeypatch):
    msg = "Error response from daemon: Docker Desktop is manually paused."
    monkeypatch.setattr(executor.subprocess, "run", _fake_docker(1, msg))
    result = executor.run_code("python", "print(1)")
    assert result.error == "sandbox_unavailable"
    assert not result.success
    assert result.exit_code is None


def test_run_code_reports_stopped_docker(monkeypatch):
    msg = "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine"
    monkeypatch.setattr(executor.subprocess, "run", _fake_docker(1, msg))
    assert executor.run_code("python", "print(1)").error == "sandbox_unavailable"


def test_user_code_error_is_not_a_sandbox_error(monkeypatch):
    msg = "ZeroDivisionError: division by zero"
    monkeypatch.setattr(executor.subprocess, "run", _fake_docker(1, msg))
    result = executor.run_code("python", "print(1/0)")
    assert result.error is None
    assert result.exit_code == 1


def test_check_sandbox_ok(monkeypatch):
    monkeypatch.setattr(executor.subprocess, "run", _fake_docker(0, ""))
    assert executor.check_sandbox() == (True, "")


def test_check_sandbox_paused(monkeypatch):
    msg = "Error response from daemon: Docker Desktop is manually paused."
    monkeypatch.setattr(executor.subprocess, "run", _fake_docker(1, msg))
    ok, message = executor.check_sandbox()
    assert not ok and "Docker Desktop" in message


def test_check_sandbox_missing_image(monkeypatch):
    msg = "Error response from daemon: No such image: code-sandbox:latest"
    monkeypatch.setattr(executor.subprocess, "run", _fake_docker(1, msg))
    ok, message = executor.check_sandbox()
    assert not ok and "docker build" in message