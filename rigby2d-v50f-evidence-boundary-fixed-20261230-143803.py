import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(os.environ["RIGBY_V50F_REPORT"])
BACKUP_ROOT = ROOT / "backups"

BASELINES = {
    "src/rigby2d_agent/task_verifier.py":
        "d0d4a37ab2ceefc692825aef03250e2636e410162fd7bed11919c79029d807d1",
    "src/rigby2d_agent/execution_controller.py":
        "796843256343834dc6875fa613f7dae86c54f5bdee1b185a19d89e549de8edc5",
    "tests/test_task_verifier.py":
        "dc9b8837cf08d9a62ce7aca0437a599561b29caa8d9dafbf192b6d16d84ca095",
    "tests/test_execution_controller.py":
        "4c844278117b8bf57e2f8c297c5218193118c17b4cc2fb7a3af79589788c8449",
}

def emit(value=""):
    with REPORT.open("a", encoding="utf-8") as f:
        f.write(str(value) + "\n")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run_command(args, label):
    emit("\n===== " + label + " =====")
    emit("COMMAND: " + " ".join(args))
    result = subprocess.run(
        args,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    emit(result.stdout)
    emit("EXIT CODE: " + str(result.returncode))
    if result.returncode != 0:
        raise RuntimeError(label + " failed with exit code " + str(result.returncode))

def replace_once(text, old, new, label, expected=1):
    count = text.count(old)
    if count != expected:
        raise RuntimeError(
            "{} anchor count {}, expected {}".format(label, count, expected)
        )
    return text.replace(old, new)

def main():
    REPORT.write_text(
        "V5.0-F evidence boundary patch\n",
        encoding="utf-8",
    )

    originals = {}
    for relative, expected in BASELINES.items():
        path = ROOT / relative
        if not path.is_file():
            raise FileNotFoundError(str(path))
        actual = sha(path)
        emit("{} baseline SHA256: {}".format(relative, actual))
        if actual != expected:
            raise RuntimeError(
                "Baseline hash mismatch for {}: {}".format(relative, actual)
            )
        originals[relative] = path.read_bytes()

    # Decode without changing the original newline convention.
    texts = {
        relative: data.decode("utf-8-sig")
        for relative, data in originals.items()
    }

    verifier = texts["src/rigby2d_agent/task_verifier.py"]

    old_inspect = '''                elif name == "inspect_project":
                    has_inspection = True
                    self._record(
                        result,
                        name,
                        "passed",
                        "已取得项目结构检查证据。",
                        payload,
                    )

                else:
                    self._record(
                        result,
                        name,
                        "passed",
                        "已取得只读工具返回的检查证据。",
                        payload,
                    )
'''
    new_inspect = '''                elif name == "inspect_project":
                    has_inspection = True
                    self._record(
                        result,
                        name,
                        "unknown",
                        "已取得项目结构检查数据；这只证明证据已检索，不代表任务验收条件通过。",
                        payload,
                    )

                else:
                    self._record(
                        result,
                        name,
                        "unknown",
                        "已取得只读工具返回的数据；这只证明证据已检索，不代表任务验收条件通过。",
                        payload,
                    )
'''
    verifier = replace_once(
        verifier, old_inspect, new_inspect,
        "TaskVerifier evidence status block"
    )
    texts["src/rigby2d_agent/task_verifier.py"] = verifier

    import re
    controller = texts["src/rigby2d_agent/execution_controller.py"]
    warning_pattern = re.compile(
        r'(?m)^[ \t]*warnings\.append\(\r?\n'
        r'[ \t]*"Task-level acceptance remains unverified: the current "\r?\n'
        r'[ \t]*"TaskVerifier does not enforce TaskDefinition\.acceptance_criteria\."\r?\n'
        r'[ \t]*\)\r?\n?'
    )
    controller, warning_count = warning_pattern.subn("", controller)
    if warning_count != 2:
        raise RuntimeError(
            "Controller stale warning count {}, expected 2".format(warning_count)
        )
    texts["src/rigby2d_agent/execution_controller.py"] = controller

    verifier_tests = texts["tests/test_task_verifier.py"]
    verifier_tests = replace_once(
        verifier_tests,
        '''    assert "validate_project" in result["passed"]
    assert "inspect_project" in result["passed"]
    assert len(runtime.calls) == 2
''',
        '''    assert "validate_project" in result["passed"]
    inspect_check = next(
        item for item in result["checks"]
        if item["name"] == "inspect_project"
    )
    assert inspect_check["status"] == "unknown"
    assert "仅证明证据已检索" in inspect_check["message"]
    assert any(
        item["tool"] == "inspect_project"
        for item in result["evidence"]
    )
    assert len(runtime.calls) == 2
''',
        "Verifier evidence retrieval test"
    )
    texts["tests/test_task_verifier.py"] = verifier_tests

    controller_tests = texts["tests/test_execution_controller.py"]
    controller_tests = replace_once(
        controller_tests,
        '''    assert report.status == 'needs_review', report.errors
    assert any('acceptance' in item.lower() for item in report.warnings)
''',
        '''    assert report.status == 'needs_review', report.errors
    assert not any(
        "does not enforce TaskDefinition.acceptance_criteria" in item
        for item in report.warnings
    )
''',
        "Controller stale warning assertion"
    )
    texts["tests/test_execution_controller.py"] = controller_tests

    # Syntax/anchor checks are complete. Create a backup before writing.
    import ast
    for relative, text in texts.items():
        ast.parse(text, filename=relative)

    import datetime
    backup_name = "v50f-evidence-boundary-" + datetime.datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )
    backup_dir = BACKUP_ROOT / backup_name
    backup_dir.mkdir(parents=True, exist_ok=False)

    for relative, data in originals.items():
        target = backup_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    emit("\nBACKUP: " + str(backup_dir))
    modified = []

    try:
        for relative, text in texts.items():
            path = ROOT / relative
            # Preserve UTF-8 BOM if the original file had one.
            prefix = b"\xef\xbb\xbf" if originals[relative].startswith(b"\xef\xbb\xbf") else b""
            path.write_bytes(prefix + text.encode("utf-8"))
            modified.append(relative)
            emit("WROTE: " + relative)
            emit("POST SHA256: " + sha(path))

        run_command(
            [sys.executable, "-m", "pytest",
             "tests/test_task_verifier.py",
             "tests/test_execution_controller.py", "-q"],
            "Targeted tests",
        )

        run_command(
            [sys.executable, "-m", "pytest", "-q"],
            "Full test suite",
        )

        run_command(
            ["git", "diff", "--check"],
            "Git diff check",
        )

        emit("\nPOST-PATCH HASHES")
        for relative in BASELINES:
            emit("{} {}".format(relative, sha(ROOT / relative)))

        emit("\nRESULT: SUCCESS")
        emit("All four files patched; all quality gates passed.")
        emit("No MCP Server or original Rigby2D files accessed.")
        print("RESULT: SUCCESS")
        print("REPORT: " + str(REPORT))
        print("BACKUP: " + str(backup_dir))

    except Exception:
        emit("\nPATCH FAILED; RESTORING ORIGINAL FILES")
        for relative, data in originals.items():
            (ROOT / relative).write_bytes(data)
            emit("RESTORED {} {}".format(relative, sha(ROOT / relative)))

        for relative, expected in BASELINES.items():
            actual = sha(ROOT / relative)
            if actual != expected:
                raise RuntimeError(
                    "Rollback hash verification failed for " + relative
                )

        emit("ROLLBACK: VERIFIED")
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception:
        with REPORT.open("a", encoding="utf-8") as f:
            f.write("\nFATAL\n" + traceback.format_exc())
        raise