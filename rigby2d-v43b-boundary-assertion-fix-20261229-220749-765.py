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
        cmd, cwd=str(ROOT), capture_output=True,
        text=True, encoding="utf-8", errors="replace"
    )

report = []
originals = {}
write_started = False

def emit(s=""):
    report.append(str(s))

try:
    emit("RIGBY2D V4.3-B ASSERTION FIX")
    emit("TIME=" + datetime.now().isoformat(timespec="seconds"))
    emit("SCOPE=2 TEST FILES ONLY")

    for rel, expected in BASELINES.items():
        path = ROOT / rel
        actual = sha(path.read_bytes())
        emit("BASELINE {} {}".format(rel, actual))
        if actual != expected:
            raise RuntimeError("Baseline mismatch: " + rel)

    for rel in TARGETS:
        originals[rel] = (ROOT / rel).read_bytes()

    backup = ROOT / "backups" / (
        "v43b-boundary-assertion-fix-" +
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

    # The first MCP error is recorded as mcp_error.
    assert '"error_type":"mcp_error"' in tool_messages[0].content
    assert '"repeated_failure_blocked":false' in tool_messages[0].content

    # The second semantic duplicate is blocked before another MCP call.
    assert '"repeated_failure_blocked":true' in tool_messages[1].content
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

        if "test_mcp_is_error_result_blocks_repeated_operation_with_new_call_id" in content:
            raise RuntimeError("Test already exists: " + rel)
        if "test_verify_rejects_unknown_runtime_tool_name_without_calling_it" in content:
            raise RuntimeError("Test already exists: " + rel)

        addition = additions[rel].replace("\r\n", "\n").replace("\n", newline)
        if not content.endswith(("\n", "\r")):
            content += newline
        content += addition
        ast.parse(content, filename=rel)
        prepared[rel] = content.encode("utf-8")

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
        emit(targeted.stderr.rstrip())
    if targeted.returncode:
        raise RuntimeError("Targeted tests failed")

    full = run([
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"
    ])
    emit("")
    emit("===== FULL TEST SUITE =====")
    emit("EXIT=" + str(full.returncode))
    emit(full.stdout.rstrip())
    if full.stderr:
        emit(full.stderr.rstrip())
    if full.returncode:
        raise RuntimeError("Full test suite failed")

    diff = run(["git", "diff", "--check"])
    emit("")
    emit("===== GIT DIFF CHECK =====")
    emit("EXIT=" + str(diff.returncode))
    emit(diff.stdout.rstrip())
    if diff.stderr:
        emit(diff.stderr.rstrip())
    if diff.returncode:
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
