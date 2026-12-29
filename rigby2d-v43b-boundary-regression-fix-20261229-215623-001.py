import ast
import hashlib
import subprocess
import sys
import traceback
from pathlib import Path
from datetime import datetime

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(sys.argv[1])

BASELINES = {
    "src/rigby2d_agent/tool_execution_loop.py":
        "3d9eb7c20f87e6dd819c64b9b7f087476b2700bfa1050758977ccfb5b199ae21",
    "tests/test_tool_execution_loop.py":
        "355d10d401107a6d880578c2d0f01fc0cb95919bbf40761da0353451358c45f4",
    "tests/test_task_verifier.py":
        "d092342d75e659ee3a1d9127e33b2a605dfe874903299e258236e5be2807e24d",
}

TARGETS = [
    "tests/test_tool_execution_loop.py",
    "tests/test_task_verifier.py",
]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run(cmd):
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

report = []
originals = {}
write_started = False

def emit(value=""):
    report.append(str(value))

try:
    emit("RIGBY2D V4.3-B BOUNDARY REGRESSION TEST FIX")
    emit("TIME=" + datetime.now().isoformat(timespec="seconds"))
    emit("PROJECT=" + str(ROOT))
    emit("SCOPE=2 TEST FILES ONLY; NO PRODUCTION SOURCE CHANGES")

    # Verify all baselines before writing anything.
    for rel, expected in BASELINES.items():
        path = ROOT / rel
        if not path.is_file():
            raise FileNotFoundError(str(path))
        actual = sha(path.read_bytes())
        emit("BASELINE {} {}".format(rel, actual))
        if actual != expected:
            raise RuntimeError("Baseline hash mismatch: " + rel)

    for rel in TARGETS:
        originals[rel] = (ROOT / rel).read_bytes()

    backup = ROOT / "backups" / (
        "v43b-boundary-regression-fix-" +
        datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    )
    backup.mkdir(parents=True, exist_ok=False)

    for rel, raw in originals.items():
        dst = backup / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        if sha(dst.read_bytes()) != sha(raw):
            raise RuntimeError("Backup verification failed: " + rel)

    emit("BACKUP=" + str(backup))
    emit("BACKUP_VERIFIED=YES")

    additions = {
        "tests/test_tool_execution_loop.py": r'''

@pytest.mark.asyncio
async def test_mcp_is_error_result_blocks_repeated_operation_with_new_call_id():
    class IsErrorMCP(FakeMCP):
        async def call_tool(self, name, arguments):
            self.calls.append((name, arguments))
            return {
                "tool": name,
                "isError": True,
                "content": [
                    {"type": "text", "text": "simulated MCP tool error"}
                ],
            }

    # Different IDs, but the same tool operation and arguments.
    first_call = call("call_is_error_1")
    second_call = call("call_is_error_2")

    llm = FakeLLM([
        assistant_tool(first_call),
        assistant_tool(second_call),
        assistant_final(),
    ])
    mcp = IsErrorMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    assert len(mcp.calls) == 1
    assert result.tool_calls_succeeded == 0
    assert result.tool_calls_failed == 2
    assert result.tool_calls == 2

    tool_messages = [item for item in result.messages if item.role == "tool"]
    assert len(tool_messages) == 2
    assert "execution_error" in tool_messages[0].content
    assert "repeated_failure" in tool_messages[1].content
''',
        "tests/test_task_verifier.py": r'''

@pytest.mark.asyncio
async def test_verify_rejects_unknown_runtime_tool_name_without_calling_it(tmp_path):
    project = tmp_path / "Character.rigby"
    project.write_text("test", encoding="utf-8")

    class UnknownNameRuntime(FakeRuntime):
        def get_tool(self, name):
            tool = dict(self.tools[name])
            tool["name"] = "future_unregistered_tool"
            return tool

    runtime = UnknownNameRuntime()
    result = await TaskVerifier(runtime).verify(
        "Inspect project",
        str(project),
    )

    assert runtime.calls == []
    assert result["status"] != "passed"
    assert result["errors"] or result["warnings"]
'''
    }

    prepared = {}
    for rel in TARGETS:
        raw = originals[rel]
        content = raw.decode("utf-8-sig")
        newline = "\r\n" if b"\r\n" in raw else "\n"

        # Avoid duplicate insertion if the baseline ever differs unexpectedly.
        if "test_mcp_is_error_result_blocks_repeated_operation_with_new_call_id" in content:
            raise RuntimeError("Regression test already exists: " + rel)
        if "test_verify_rejects_unknown_runtime_tool_name_without_calling_it" in content:
            raise RuntimeError("Regression test already exists: " + rel)

        addition = additions[rel].replace("\r\n", "\n").replace("\n", newline)
        if not content.endswith(("\n", "\r")):
            content += newline
        content += addition

        ast.parse(content, filename=rel)
        prepared[rel] = content.encode("utf-8")

    # Mark write started before the first write so partial writes are rolled back.
    write_started = True
    for rel in TARGETS:
        path = ROOT / rel
        path.write_bytes(prepared[rel])
        if sha(path.read_bytes()) != sha(prepared[rel]):
            raise RuntimeError("Post-write hash mismatch: " + rel)

    emit("PATCH_WRITE=SUCCESS")
    emit("AST=PASS")

    targeted = run([
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "tests/test_tool_execution_loop.py",
        "tests/test_task_verifier.py",
    ])
    emit("")
    emit("===== TARGETED TESTS =====")
    emit("EXIT=" + str(targeted.returncode))
    emit(targeted.stdout.rstrip())
    if targeted.stderr:
        emit("STDERR:")
        emit(targeted.stderr.rstrip())
    if targeted.returncode != 0:
        raise RuntimeError("Targeted tests failed")

    full = run([
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"
    ])
    emit("")
    emit("===== FULL TEST SUITE =====")
    emit("EXIT=" + str(full.returncode))
    emit(full.stdout.rstrip())
    if full.stderr:
        emit("STDERR:")
        emit(full.stderr.rstrip())
    if full.returncode != 0:
        raise RuntimeError("Full test suite failed")

    diff = run(["git", "diff", "--check"])
    emit("")
    emit("===== GIT DIFF CHECK =====")
    emit("EXIT=" + str(diff.returncode))
    emit(diff.stdout.rstrip())
    if diff.stderr:
        emit("STDERR:")
        emit(diff.stderr.rstrip())
    if diff.returncode != 0:
        raise RuntimeError("git diff --check failed")

    for rel in TARGETS:
        emit("FINAL_SHA256 {} {}".format(rel, sha((ROOT / rel).read_bytes())))

    emit("RESULT=SUCCESS")
    emit("ROLLBACK=NOT_REQUIRED")

except Exception:
    emit("")
    emit("RESULT=FAILED")
    emit(traceback.format_exc())

    if write_started and originals:
        errors = []
        for rel, raw in originals.items():
            try:
                path = ROOT / rel
                path.write_bytes(raw)
                if sha(path.read_bytes()) != sha(raw):
                    raise RuntimeError("Restored hash mismatch")
            except Exception as exc:
                errors.append("{}: {}".format(rel, exc))

        if errors:
            emit("ROLLBACK=FAILED")
            emit("\n".join(errors))
        else:
            emit("ROLLBACK=SUCCESS")
    else:
        emit("ROLLBACK=NOT_NEEDED")

    OUT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("REPORT=" + str(OUT))
    print("RESULT=FAILED")
    sys.exit(1)

OUT.write_text("\n".join(report) + "\n", encoding="utf-8")
print("REPORT=" + str(OUT))
print("RESULT=SUCCESS")
