"""Runs untrusted code inside a locked-down, throw-away Docker container."""

import subprocess
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from src.config import settings
from src.sandbox.languages import UnsupportedLanguageError, get_language

IMAGE_NAME = "code-sandbox:latest"
MAX_OUTPUT_CHARS = 10_000
COMPILE_TIMEOUT_SECONDS = 30
WORK_ROOT = Path(".sandbox_tmp")


@dataclass
class ExecutionResult:
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    timed_out: bool = False
    duration: float = 0.0
    # Set only when the SANDBOX has a problem (not when the user's code fails)
    error: str | None = None

    @property
    def success(self) -> bool:
        return self.error is None and not self.timed_out and self.exit_code == 0

    def to_dict(self) -> dict:
        data = asdict(self)
        data["success"] = self.success
        return data


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + f"\n... [output truncated at {MAX_OUTPUT_CHARS} characters]"

DOCKER_FAILURE_MARKERS = (
    "failed to connect to the docker api",
    "cannot connect to the docker daemon",
    "error during connect",
    "is the docker daemon running",
    "unable to find image",
    "pull access denied",
    "docker: error response from daemon",
    "docker desktop",
    "dockerdesktoplinuxengine",
)


def _docker_failed(stderr: str) -> bool:
    """True when Docker itself failed (not running, image missing), not the user's code."""
    text = (stderr or "").lower()
    return any(marker in text for marker in DOCKER_FAILURE_MARKERS)


def _kill_container(name: str) -> None:
    try:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=15)
    except Exception:
        pass


def _build_script(spec, timeout: int) -> str:
    steps = ["mkdir -p /tmp/work", "cp /code/* /tmp/work/", "cd /tmp/work"]
    if spec.compile_cmd:
        steps.append(f"timeout -k 2 {COMPILE_TIMEOUT_SECONDS} {spec.compile_cmd}")
    steps.append(f"timeout -k 2 {timeout} {spec.run_cmd}")
    return " && ".join(steps)


def run_code(
    language: str,
    code: str,
    stdin: str = "",
    timeout: int | None = None,
) -> ExecutionResult:
    """Run code in an isolated container and return stdout, stderr and status."""
    try:
        spec = get_language(language)
    except UnsupportedLanguageError as exc:
        return ExecutionResult(stderr=str(exc), error="unsupported_language")

    if not code or not code.strip():
        return ExecutionResult(stderr="No code was provided.", error="empty_code")

    timeout = timeout or settings.sandbox_timeout_seconds
    container_name = f"sandbox-{uuid.uuid4().hex[:12]}"
    WORK_ROOT.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(dir=WORK_ROOT) as workdir:
        workdir_path = Path(workdir).resolve()
        (workdir_path / spec.filename).write_text(code, encoding="utf-8")

        cmd = [
            "docker", "run", "--rm", "-i",
            "--name", container_name,
            "--network", "none",                           # no internet
            "--memory", settings.sandbox_memory_limit,     # RAM limit
            "--memory-swap", settings.sandbox_memory_limit,
            "--cpus", "1",                                 # CPU limit
            "--pids-limit", "128",                         # stops fork bombs
            "--read-only",                                 # read-only filesystem
            "--tmpfs", "/tmp:rw,exec,nosuid,size=64m",     # small scratch space
            "--cap-drop", "ALL",                           # no special privileges
            "--security-opt", "no-new-privileges",
            "--user", "1000:1000",                         # non-root
            "--env", "HOME=/tmp",
            "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--mount", f"type=bind,source={workdir_path},target=/code,readonly",
            IMAGE_NAME,
            "sh", "-c", _build_script(spec, timeout),
        ]

        start = time.time()
        backstop = timeout + COMPILE_TIMEOUT_SECONDS + 15  # safety net only
        try:
            proc = subprocess.run(
                cmd,
                input=stdin or "",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=backstop,
            )
        except subprocess.TimeoutExpired:
            _kill_container(container_name)
            return ExecutionResult(
                stderr=f"Execution exceeded the {timeout}s time limit and was stopped.",
                timed_out=True,
                duration=time.time() - start,
            )
        except FileNotFoundError:
            return ExecutionResult(
                stderr="Docker is not installed or not on PATH.",
                error="docker_not_found",
            )

        duration = time.time() - start
        code_ = proc.returncode
        stderr = proc.stderr

        # Docker itself failed (daemon not running, image missing, ...)
        if code_ != 0 and _docker_failed(stderr):
            return ExecutionResult(
                stderr=_truncate(stderr),
                duration=duration,
                error="sandbox_unavailable",
            )

        # `timeout` returns 124 (or 137 if it had to force-kill)
        if code_ == 124 or (code_ == 137 and duration >= timeout):
            return ExecutionResult(
                stdout=_truncate(proc.stdout),
                stderr=_truncate(
                    stderr + f"\nExecution exceeded the {timeout}s time limit and was stopped."
                ),
                timed_out=True,
                duration=duration,
            )

        if code_ == 137:
            stderr += "\nProcess was killed (most likely it exceeded the memory limit)."

        return ExecutionResult(
            stdout=_truncate(proc.stdout),
            stderr=_truncate(stderr),
            exit_code=code_,
            duration=duration,
        )


def check_sandbox() -> tuple[bool, str]:
    """Quick pre-flight check: is Docker reachable and is the sandbox image built?

    Returns (ok, message). The message is shown to the user when ok is False.
    """
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", IMAGE_NAME],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except FileNotFoundError:
        return False, "Docker is not installed or not on PATH."
    except subprocess.TimeoutExpired:
        return False, (
            "Docker did not respond in time. Please make sure Docker Desktop "
            "is running (and not paused), then try again."
        )

    if proc.returncode == 0:
        return True, ""

    error_text = (proc.stderr or "").lower()
    if "no such image" in error_text or "no such object" in error_text:
        return False, (
            "The sandbox image is missing. Build it with: "
            "docker build -t code-sandbox:latest -f src/sandbox/docker/Dockerfile.multi "
            "src/sandbox/docker"
        )
    return False, (
        "The code sandbox is not available. Please make sure Docker Desktop "
        "is running (and not paused), then try again."
    )

if __name__ == "__main__":
    # Quick manual test:  uv run python -m src.sandbox.executor
    print(run_code("python", 'print("Hello from the sandbox!")').to_dict())