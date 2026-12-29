import ast
import hashlib
import shutil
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
    p = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True,
        text=True, encoding="utf-8", errors="replace"
    )
    return p.returncode, p.stdout, p.stderr

def emit(s=""):
    report.append(str(s))

report = []
originals = {}
backup = None
write_started = False

try:
    emit("RIGBY2D V4.3-B BOUNDARY REGRESSION TEST PATCH")
    emit("TIME=" + datetime.now().isoformat(timespec="seconds"))
    emit("PROJECT=" + str(ROOT))
    emit("SCOPE=2 TEST FILES ONLY; NO PRODUCTION SOURCE CHANGES")

    # Baseline checks, before any write.
    for rel, expected in BASELINES.items():
        path = ROOT / rel
        raw = path.read_bytes()
        actual = sha(raw)
        emit("BASELINE {} {}".format(rel, actual))
        if actual != expected:
            raise RuntimeError("Baseline hash mismatch: " + rel)

    for rel in TARGETS:
        originals[rel] = (ROOT / rel).read_bytes()

    backup = ROOT / "backups" / (
        "v43b-boundary-tests-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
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
async def test_mcp_is_error_result_is_not_replayed_for_same_call_id():
    class IsErrorMCP(FakeMCP):
        async def call_tool(self, name, arguments):
            self.calls.append((name, arguments))
            return {
                "tool": name,
                "isError": True,
                "content": [{"type": "text", "text": "simulated MCP tool error"}],
            }

    repeated_call = call("call_is_error")
    llm = FakeLLM([
        assistant_tool(repeated_call),
        assistant_tool(repeated_call),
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

    # Append with the original file newline style and preserve bytes otherwise.
    prepared = {}
    for rel in TARGETS:
        raw = originals[rel]
        text = raw.decode("utf-8-sig")
        newline = "\r\n" if b"\r\n" in raw else "\n"
        addition = additions[rel].replace("\r\n", "\n").replace("\n", newline)
        if not text.endswith(("\n", "\r")):
            text += newline
        text += addition
        ast.parse(text, filename=rel)
        prepared[rel] = text.encode("utf-8")

    # Write each file; rollback tracks partial writes as well.
    write_started = True
    for rel in TARGETS:
        (ROOT / rel).write_bytes(prepared[rel])
        if sha((ROOT / rel).read_bytes()) != sha(prepared[rel]):
            raise RuntimeError("Post-write hash mismatch: " + rel)

    emit("PATCH_WRITE=SUCCESS")
    emit("AST=PASS")

    python = sys.executable

    targeted = [
        python, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "tests/test_tool_execution_loop.py",
        "tests/test_task_verifier.py",
    ]
    code, stdout, stderr = run(targeted)
    emit("")
    emit("===== TARGETED TESTS =====")
    emit("EXIT=" + str(code))
    emit(stdout.rstrip())
    if stderr:
        emit(stderr.rstrip())
    if code:
        raise RuntimeError("Targeted tests failed")

    code, stdout, stderr = run([
        python, "-m", "pytest", "-q", "-p", "no:cacheprovider"
    ])
    emit("")
    emit("===== FULL TEST SUITE =====")
    emit("EXIT=" + str(code))
    emit(stdout.rstrip())
    if stderr:
        emit(stderr.rstrip())
    if code:
        raise RuntimeError("Full test suite failed")

    code, stdout, stderr = run(["git", "diff", "--check"])
    emit("")
    emit("===== GIT DIFF CHECK =====")
    emit("EXIT=" + str(code))
    emit(stdout.rstrip())
    if stderr:
        emit(stderr.rstrip())
    if code:
        raise RuntimeError("git diff --check failed")

    for rel in TARGETS:
        emit("FINAL_SHA256 {} {}".format(rel, sha((ROOT / rel).read_bytes())))

    emit("RESULT=SUCCESS")
    emit("ROLLBACK=NOT_REQUIRED")

except Exception:
    emit("")
    emit("PATCH_RESULT=FAILED")
    emit(traceback.format_exc())

    if write_started and originals:
        rollback_errors = []
        for rel, raw in originals.items():
            try:
                (ROOT / rel).write_bytes(raw)
                if sha((ROOT / rel).read_bytes()) != sha(raw):
                    raise RuntimeError("Restored hash mismatch")
            except Exception as exc:
                rollback_errors.append("{}: {}".format(rel, exc))

        if rollback_errors:
            emit("ROLLBACK=FAILED")
            emit("\n".join(rollback_errors))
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