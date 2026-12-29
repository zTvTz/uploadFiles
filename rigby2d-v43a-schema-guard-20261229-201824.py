import hashlib
import shutil
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(sys.argv[1])

TARGETS = {
    "src/rigby2d_agent/tool_execution_loop.py":
        "079bf4b9373041c9f1b7a43c8a7309e89d362f7fef0b56e83408afa8849c5b27",
    "tests/test_tool_execution_loop.py":
        "d43051a13f0eaead5a95062e9c7f6a01eafe4c402396a51d4bd6b8a2b150f157",
}

report = []
backups = {}
patched = False

def emit(value=""):
    report.append(str(value))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def run(args, label):
    emit("")
    emit("COMMAND: " + label)
    result = subprocess.run(
        args,
        cwd=str(PROJECT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    emit("EXIT: " + str(result.returncode))
    if result.stdout:
        emit(result.stdout.rstrip())
    if result.stderr:
        emit("STDERR:")
        emit(result.stderr.rstrip())
    return result.returncode

def restore():
    emit("")
    emit("ROLLBACK STARTED")
    for relative, original in backups.items():
        path = PROJECT / relative
        path.write_bytes(original)
        actual = digest(path.read_bytes())
        expected = TARGETS[relative]
        emit("RESTORE {} SHA256={} EXPECTED={}".format(
            relative, actual, expected
        ))
        if actual != expected:
            raise RuntimeError("Rollback hash mismatch: " + relative)
    emit("ROLLBACK=SUCCESS")

try:
    emit("RIGBY2D V4.3-A AGENT SCHEMA GUARD PATCH")
    emit("TIME: " + datetime.now().isoformat(timespec="seconds"))
    emit("PROJECT: " + str(PROJECT))

    paths = {relative: PROJECT / relative for relative in TARGETS}

    # Verify every baseline before making any changes.
    for relative, expected in TARGETS.items():
        path = paths[relative]
        if not path.is_file():
            raise RuntimeError("Missing target: " + relative)
        raw = path.read_bytes()
        actual = digest(raw)
        emit("BASELINE {} {}".format(relative, actual))
        if actual != expected:
            raise RuntimeError(
                "Baseline mismatch; refusing to patch: " + relative
            )
        backups[relative] = raw

    source_path = paths["src/rigby2d_agent/tool_execution_loop.py"]
    test_path = paths["tests/test_tool_execution_loop.py"]

    source = backups["src/rigby2d_agent/tool_execution_loop.py"].decode("utf-8")
    tests = backups["tests/test_tool_execution_loop.py"].decode("utf-8")

    old_guard = '''                    runtime_schema = runtime_tool.get("inputSchema")
                    if runtime_schema is not None and runtime_schema != expected_schema:
                        raise ToolExecutionError(
                            f"Runtime schema drift detected for {tool_call.name!r}; "
                            "tool execution was blocked."
                        )
'''

    new_guard = '''                    runtime_schema = runtime_tool.get("inputSchema")
                    if (
                        not isinstance(expected_schema, Mapping)
                        or not isinstance(runtime_schema, Mapping)
                        or runtime_schema != expected_schema
                    ):
                        raise ToolExecutionError(
                            f"Runtime schema missing or drift detected for "
                            f"{tool_call.name!r}; tool execution was blocked."
                        )
'''

    if source.count(old_guard) != 1:
        raise RuntimeError(
            "Expected exactly one schema guard anchor; found {}".format(
                source.count(old_guard)
            )
        )

    additions = '''

@pytest.mark.asyncio
async def test_runtime_tool_missing_schema_is_blocked_before_call():
    class MissingSchemaMCP(FakeMCP):
        def get_tool(self, name):
            return {"name": name, "annotations": READ_ONLY}

    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = MissingSchemaMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    assert result.tool_calls_failed == 1
    assert mcp.calls == []


@pytest.mark.asyncio
async def test_runtime_tool_schema_drift_is_blocked_before_call():
    class DriftedSchemaMCP(FakeMCP):
        def get_tool(self, name):
            schema = retrieval()["selected"][0]["inputSchema"]
            changed = {
                **schema,
                "properties": {
                    "path": {"type": "integer"},
                },
            }
            return {
                "name": name,
                "inputSchema": changed,
                "annotations": READ_ONLY,
            }

    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = DriftedSchemaMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    assert result.tool_calls_failed == 1
    assert mcp.calls == []


@pytest.mark.asyncio
async def test_tool_execution_loop_passes_expected_schema_to_mcp_runtime():
    from rigby2d_agent.mcp_runtime import MCPRuntime

    class GuardedMCP(FakeMCP, MCPRuntime):
        def __init__(self):
            FakeMCP.__init__(self)
            self.expected_schemas = []

        def get_tool(self, name):
            return {
                "name": name,
                "inputSchema": retrieval()["selected"][0]["inputSchema"],
                "annotations": READ_ONLY,
            }

        async def call_tool(self, name, arguments, *, expected_schema=None):
            self.expected_schemas.append((name, expected_schema))
            return await FakeMCP.call_tool(self, name, arguments)

    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = GuardedMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    expected = retrieval()["selected"][0]["inputSchema"]
    assert result.tool_calls_succeeded == 1
    assert len(mcp.calls) == 1
    assert mcp.expected_schemas == [("inspect_project", expected)]
'''

    if "test_runtime_tool_missing_schema_is_blocked_before_call" in tests:
        raise RuntimeError("Regression tests already exist; refusing duplicate append.")

    if not tests.endswith("\n"):
        tests += "\n"

    patched_source = source.replace(old_guard, new_guard, 1)
    patched_tests = tests + additions

    # Create a unique backup directory; never overwrite an existing backup.
    backup_dir = PROJECT / "backups" / (
        "v43a-schema-guard-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    )
    backup_dir.mkdir(parents=True, exist_ok=False)

    for relative, original in backups.items():
        backup_file = backup_dir / Path(relative).name
        backup_file.write_bytes(original)
        if digest(backup_file.read_bytes()) != TARGETS[relative]:
            raise RuntimeError("Backup verification failed: " + relative)

    emit("BACKUP: " + str(backup_dir))

    try:
        source_path.write_bytes(patched_source.encode("utf-8"))
        test_path.write_bytes(patched_tests.encode("utf-8"))
        patched = True

        emit("PATCHED SOURCE SHA256: " + digest(source_path.read_bytes()))
        emit("PATCHED TEST SHA256: " + digest(test_path.read_bytes()))

        # Syntax validation before pytest.
        for relative in TARGETS:
            path = paths[relative]
            result = subprocess.run(
                [sys.executable, "-m", "py_compile", str(path)],
                cwd=str(PROJECT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            emit("PY_COMPILE {} EXIT={}".format(relative, result.returncode))
            if result.stdout:
                emit(result.stdout.rstrip())
            if result.stderr:
                emit(result.stderr.rstrip())
            if result.returncode != 0:
                raise RuntimeError("Python compile failed: " + relative)

        targeted = run(
            [
                sys.executable, "-m", "pytest", "-q",
                "tests/test_tool_execution_loop.py",
            ],
            "Targeted tool execution loop tests",
        )
        if targeted != 0:
            raise RuntimeError("Targeted tests failed.")

        full = run(
            [sys.executable, "-m", "pytest", "-q"],
            "Full test suite",
        )
        if full != 0:
            raise RuntimeError("Full test suite failed.")

        diff = run(
            ["git", "diff", "--check"],
            "git diff --check",
        )
        if diff != 0:
            raise RuntimeError("git diff --check failed.")

        emit("")
        emit("RESULT=SUCCESS")
        emit("ROLLBACK=NOT_REQUIRED")

    except Exception:
        emit("PATCH_OR_TEST_FAILURE")
        emit(traceback.format_exc())
        restore()
        patched = False
        raise

except Exception:
    emit("")
    emit("RESULT=FAILED")
    emit(traceback.format_exc())
    if backups and patched:
        try:
            restore()
        except Exception:
            emit("ROLLBACK=FAILED")
            emit(traceback.format_exc())
    OUTPUT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("REPORT=" + str(OUTPUT))
    print("RESULT=FAILED")
    sys.exit(1)

OUTPUT.write_text("\n".join(report) + "\n", encoding="utf-8")
print("REPORT=" + str(OUTPUT))
print("RESULT=SUCCESS")
