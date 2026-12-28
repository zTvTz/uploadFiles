from pathlib import Path
import ast
import hashlib
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])
BACKUP_ROOT = PROJECT / "backups"
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = BACKUP_ROOT / f"v42d-task-verifier-schema-guard-{STAMP}"

TARGETS = [
    Path("src/rigby2d_agent/task_verifier.py"),
    Path("tests/test_task_verifier.py"),
]

lines = []

def log(value=""):
    lines.append(str(value))
    print(value)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run(args, label):
    log("")
    log("===== " + label + " =====")
    result = subprocess.run(
        args,
        cwd=str(PROJECT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log(result.stdout.rstrip())
    log(f"EXIT_CODE={result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}")

originals = {}
written = []
rollback_ok = False

try:
    source_path = PROJECT / TARGETS[0]
    test_path = PROJECT / TARGETS[1]

    for relative in TARGETS:
        path = PROJECT / relative
        if not path.is_file():
            raise FileNotFoundError(str(path))
        originals[relative] = path.read_bytes()
        log(f"BASELINE {relative}: {sha(originals[relative])}")

    source = originals[TARGETS[0]].decode("utf-8-sig")
    tests = originals[TARGETS[1]].decode("utf-8-sig")

    import_anchor = "from rigby2d_agent.mcp_runtime import WORKSPACE"
    call_anchor = "                raw = await self.runtime.call_tool(name, arguments)"

    if source.count(import_anchor) != 1:
        raise RuntimeError("TaskVerifier import anchor is not unique.")
    if source.count(call_anchor) != 1:
        raise RuntimeError("TaskVerifier call_tool anchor is not unique.")
    if "expected_schema=schema" in source:
        raise RuntimeError("Schema guard already appears to be implemented.")
    if "test_task_verifier_passes_expected_schema_to_mcp_runtime" in tests:
        raise RuntimeError("Regression test already exists.")

    patched_source = source.replace(
        import_anchor,
        "from rigby2d_agent.mcp_runtime import MCPRuntime, WORKSPACE",
        1,
    )

    replacement = '''                if isinstance(self.runtime, MCPRuntime):
                    raw = await self.runtime.call_tool(
                        name,
                        arguments,
                        expected_schema=schema,
                    )
                else:
                    raw = await self.runtime.call_tool(name, arguments)'''

    patched_source = patched_source.replace(call_anchor, replacement, 1)

    regression_test = '''

@pytest.mark.asyncio
async def test_task_verifier_passes_expected_schema_to_mcp_runtime(tmp_path):
    from rigby2d_agent.mcp_runtime import MCPRuntime

    class GuardedRuntime(FakeRuntime, MCPRuntime):
        def __init__(self):
            FakeRuntime.__init__(self)
            self.expected_schemas = []

        async def call_tool(self, name, arguments=None, *, expected_schema=None):
            self.expected_schemas.append((name, expected_schema))
            return await FakeRuntime.call_tool(self, name, arguments)

    project = tmp_path / "Character.rigby"
    project.write_text("test", encoding="utf-8")

    runtime = GuardedRuntime()
    result = await TaskVerifier(runtime).verify(
        "Inspect project",
        str(project),
    )

    assert result["status"] == "passed"
    assert len(runtime.expected_schemas) == 2
    assert all(schema == SCHEMA for _, schema in runtime.expected_schemas)
    assert {name for name, _ in runtime.expected_schemas} == {
        "validate_project",
        "inspect_project",
    }
'''

    # 关键修正：文件结尾严格保留一个换行符。
    patched_tests = tests.rstrip() + regression_test.rstrip() + "\n"

    ast.parse(patched_source)
    ast.parse(patched_tests)

    BACKUP.mkdir(parents=True, exist_ok=False)
    for relative in TARGETS:
        destination = BACKUP / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT / relative, destination)

    log(f"BACKUP={BACKUP}")

    try:
        source_path.write_text(
            patched_source, encoding="utf-8", newline="\n"
        )
        written.append(TARGETS[0])

        test_path.write_text(
            patched_tests, encoding="utf-8", newline="\n"
        )
        written.append(TARGETS[1])

        for relative in TARGETS:
            data = (PROJECT / relative).read_bytes()
            ast.parse(data.decode("utf-8-sig"))
            log(f"PATCHED {relative}: {sha(data)}")

        run(
            [
                sys.executable, "-m", "pytest", "-q",
                "tests/test_task_verifier.py",
                "tests/test_v41_runtime_contract.py",
                "tests/test_tool_execution_loop.py",
            ],
            "TARGETED SECURITY TESTS",
        )

        run(
            [sys.executable, "-m", "pytest", "-q"],
            "FULL TEST SUITE",
        )

        run(["git", "diff", "--check"], "GIT DIFF CHECK")

        log("")
        log("===== FINAL FILE HASHES =====")
        for relative in TARGETS:
            log(f"{relative}: {sha((PROJECT / relative).read_bytes())}")

        log("RESULT=SUCCESS")
        log("ROLLBACK=NOT_REQUIRED")

    except Exception:
        log("")
        log("===== FAILURE: RESTORING ORIGINAL FILES =====")

        for relative, data in originals.items():
            (PROJECT / relative).write_bytes(data)

        rollback_ok = True
        for relative, data in originals.items():
            actual = (PROJECT / relative).read_bytes()
            matched = sha(actual) == sha(data)
            log(
                f"ROLLBACK_VERIFY {relative}: "
                f"{'PASS' if matched else 'FAIL'}"
            )
            if not matched:
                rollback_ok = False

        log(f"ROLLBACK={'SUCCESS' if rollback_ok else 'FAILED'}")
        raise

except Exception as exc:
    log("")
    log(f"RESULT=FAILED: {type(exc).__name__}: {exc}")
    log(traceback.format_exc())

finally:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

if any(line.startswith("RESULT=FAILED") for line in lines):
    if not rollback_ok and written:
        sys.exit(2)
    sys.exit(1)
