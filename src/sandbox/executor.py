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
MAX_OUTPUT_CHARS = 10_000       # what we keep and show
OUTPUT_CAP_BYTES = 20_000       # what the container lets through (more, so we can tell it was cut)
FILE_SIZE_LIMIT_BLOCKS = 2048   # 512-byte blocks: no file the program writes may exceed 1 MiB
COMPILE_TIMEOUT_SECONDS = 30
WORK_ROOT = Path(".sandbox_tmp")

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


@dataclass
class ExecutionResult:
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    timed_out: bool = False
    duration: float = 0.0
    # Set only when the SANDBOX has a problem (not when the user's code fails)
    error: str | None = None
    # True when the program printed more than we keep, and the output was cut
    output_truncated: bool = False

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
    """The shell script that runs inside the container.

    - no file the program writes can exceed 1 MiB (`ulimit -f`), which also stops output floods
    - output goes to files, not pipes, so leftover child processes can never hold the run open
    - when the program ends, every leftover process is killed
    - only the first OUTPUT_CAP_BYTES of each output are sent back
    - the program's real exit code is kept (124 means it ran out of time)
    """
    cap = OUTPUT_CAP_BYTES + 1
    lines = [
        f"ulimit -f {FILE_SIZE_LIMIT_BLOCKS}",
        "mkdir -p /tmp/work && cp /code/* /tmp/work/ && cd /tmp/work || exit 1",
    ]
    if spec.compile_cmd:
        lines.append(
            f"timeout -k 2 {COMPILE_TIMEOUT_SECONDS} {spec.compile_cmd} > /tmp/compile.log 2>&1 "
            f"|| {{ s=$?; head -c {cap} /tmp/compile.log >&2; exit $s; }}"
        )
    lines += [
        f"timeout -k 2 {timeout} {spec.run_cmd} > /tmp/stdout.log 2> /tmp/stderr.log",
        "code=$?",
        "kill -9 -1 2>/dev/null",  # a built-in command, so it works even when no process can be forked
        f"head -c {cap} /tmp/stdout.log",
        f"head -c {cap} /tmp/stderr.log >&2",
        "exit $code",
    ]
    return "; ".join(lines)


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
        compile_allowance = COMPILE_TIMEOUT_SECONDS if spec.compile_cmd else 0
        backstop = timeout + compile_allowance + 10  # safety net only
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
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        truncated = len(stdout) > MAX_OUTPUT_CHARS or len(stderr) > MAX_OUTPUT_CHARS

        # Docker itself failed (not running, paused, image missing, ...)
        if code_ != 0 and _docker_failed(stderr):
            return ExecutionResult(
                stderr=_truncate(stderr),
                duration=duration,
                error="sandbox_unavailable",
            )

        # `timeout` returns 124 (or 137 if it had to force-kill)
        if code_ == 124 or (code_ == 137 and duration >= timeout):
            return ExecutionResult(
                stdout=_truncate(stdout),
                stderr=_truncate(
                    stderr + f"\nExecution exceeded the {timeout}s time limit and was stopped."
                ),
                timed_out=True,
                duration=duration,
                output_truncated=truncated,
            )

        if code_ == 137:
            stderr += "\nProcess was killed (most likely it exceeded the memory limit)."
        if truncated and code_ != 0:
            stderr += (
                f"\nThe program printed more than {MAX_OUTPUT_CHARS} characters, "
                "so its output was cut and it was stopped."
            )

        return ExecutionResult(
            stdout=_truncate(stdout),
            stderr=_truncate(stderr),
            exit_code=code_,
            duration=duration,
            output_truncated=truncated,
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