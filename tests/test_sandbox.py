import pytest

from src.sandbox.executor import check_sandbox, run_code

_SANDBOX_OK, _SANDBOX_MSG = check_sandbox()
pytestmark = pytest.mark.skipif(not _SANDBOX_OK, reason=f"Docker sandbox unavailable: {_SANDBOX_MSG}")


# ---------- Happy path: every language ----------

def test_python():
    r = run_code("python", 'print("hello")')
    assert r.success and r.stdout.strip() == "hello"


def test_javascript():
    r = run_code("javascript", 'console.log("hello")')
    assert r.success and r.stdout.strip() == "hello"


def test_java():
    code = (
        "public class Main {\n"
        '    public static void main(String[] args) { System.out.println("hello"); }\n'
        "}\n"
    )
    r = run_code("java", code)
    assert r.success and r.stdout.strip() == "hello"


def test_c():
    code = '#include <stdio.h>\nint main(){ printf("hello\\n"); return 0; }\n'
    r = run_code("c", code)
    assert r.success and r.stdout.strip() == "hello"


def test_cpp():
    code = '#include <iostream>\nint main(){ std::cout << "hello" << std::endl; }\n'
    r = run_code("c++", code)  # alias works
    assert r.success and r.stdout.strip() == "hello"


# ---------- Input / errors ----------

def test_stdin():
    r = run_code("python", "print(input().upper())", stdin="abc\n")
    assert r.success and r.stdout.strip() == "ABC"


def test_runtime_error_is_reported():
    r = run_code("python", "print(1/0)")
    assert r.error is None and not r.success
    assert "ZeroDivisionError" in r.stderr


def test_compile_error_is_reported():
    r = run_code("c", "int main( { return 0; }")
    assert r.error is None and not r.success
    assert "error" in r.stderr.lower()


def test_unsupported_language():
    r = run_code("cobol", "DISPLAY 'HI'.")
    assert r.error == "unsupported_language"


def test_empty_code():
    r = run_code("python", "   ")
    assert r.error == "empty_code"


# ---------- Safety: attacks must be contained ----------

def test_infinite_loop_is_stopped():
    r = run_code("python", "while True:\n    pass", timeout=3)
    assert r.timed_out and not r.success


def test_network_is_blocked():
    code = (
        "import urllib.request\n"
        "urllib.request.urlopen('http://example.com', timeout=3)\n"
    )
    r = run_code("python", code)
    assert r.error is None and not r.success


def test_cannot_write_to_filesystem():
    r = run_code("python", "open('/etc/hacked', 'w').write('x')")
    assert r.error is None and not r.success


def test_cannot_modify_mounted_code():
    r = run_code("python", "import os; os.remove('/code/main.py')")
    assert r.error is None and not r.success


def test_memory_bomb_is_stopped():
    r = run_code("python", "x = bytearray(1024 * 1024 * 1024)\nprint(len(x))")
    assert r.error is None and not r.success


def test_fork_bomb_is_contained():
    r = run_code("python", "import os\nwhile True:\n    os.fork()", timeout=5)
    assert r.error is None and not r.success
    



# ---------- Output limits and exit codes ----------

def test_endless_output_is_cut_and_stopped():
    r = run_code("python", "while True:\n    print('x' * 100)", timeout=5)
    assert r.error is None and not r.success
    assert r.output_truncated
    assert len(r.stdout) < 11_000
    assert r.duration < 20


def test_endless_error_output_is_cut_and_stopped():
    code = "import sys\nwhile True:\n    sys.stderr.write('x' * 100 + '\\n')"
    r = run_code("python", code, timeout=5)
    assert r.error is None and not r.success
    assert r.output_truncated
    assert len(r.stderr) < 11_000


def test_normal_large_output_is_not_flagged():
    r = run_code("python", "print('a' * 5000)")
    assert r.success and not r.output_truncated
    assert len(r.stdout.strip()) == 5000


def test_exit_code_is_preserved():
    r = run_code("python", "import sys\nsys.exit(3)")
    assert r.error is None and r.exit_code == 3 and not r.success
    


def test_fork_bomb_does_not_keep_the_run_open():
    r = run_code("python", "import os\nwhile True:\n    os.fork()", timeout=5)
    assert r.error is None and not r.success
    assert r.duration < 15


def test_leftover_child_process_does_not_delay_the_result():
    code = "import subprocess\nsubprocess.Popen(['sleep', '60'])\nprint('done')"
    r = run_code("python", code, timeout=10)
    assert r.success and r.stdout.strip() == "done"
    assert r.duration < 10