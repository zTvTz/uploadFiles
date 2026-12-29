import ast
import hashlib
import subprocess
import sys
import traceback
from pathlib import Path
from datetime import datetime

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])

TARGETS = [
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/task_verifier.py",
    "tests/test_tool_execution_loop.py",
    "tests/test_task_verifier.py",
    "tests/test_tool_execution_escalation.py",
]

KEYS = (
    "isError", "retry", "replay", "call_tool",
    "tool_calls_failed", "tool_calls_succeeded",
    "unknown", "required_tools", "get_tool",
    "is_read_only_tool", "validation_explicitly_failed",
)

out = []

def emit(s=""):
    out.append(str(s))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def excerpt(path, terms, radius=8):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    hits = set()
    for i, line in enumerate(lines):
        if any(term.lower() in line.lower() for term in terms):
            hits.update(range(max(0, i-radius), min(len(lines), i+radius+1)))
    previous = -2
    for i in sorted(hits):
        if i > previous + 1:
            emit("...")
        emit("{:5d}: {}".format(i+1, lines[i]))
        previous = i

try:
    emit("RIGBY2D V4.3-B BOUNDARY CHECK")
    emit("TIME=" + datetime.now().isoformat(timespec="seconds"))
    emit("MODE=READ_ONLY")
    emit("PROJECT=" + str(ROOT))

    for rel in TARGETS:
        p = ROOT / rel
        if not p.is_file():
            raise FileNotFoundError(rel)
        source = p.read_text(encoding="utf-8-sig")
        ast.parse(source, filename=rel)
        emit("")
        emit("===== {} =====".format(rel))
        emit("SHA256=" + sha(p))
        excerpt(p, KEYS)

    tests = [
        "tests/test_tool_execution_loop.py",
        "tests/test_task_verifier.py",
        "tests/test_tool_execution_escalation.py",
    ]
    emit("")
    emit("===== TEST DISCOVERY: EXISTING RELEVANT TESTS =====")
    for rel in tests:
        p = ROOT / rel
        lines = p.read_text(encoding="utf-8-sig").splitlines()
        emit("-- " + rel)
        for i, line in enumerate(lines):
            if line.lstrip().startswith(("def test_", "async def test_")):
                emit("{:5d}: {}".format(i+1, line.strip()))

    cmd = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "tests/test_tool_execution_loop.py",
        "tests/test_task_verifier.py",
        "tests/test_tool_execution_escalation.py",
    ]
    emit("")
    emit("===== TARGETED TEST RUN =====")
    result = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True,
        text=True, encoding="utf-8", errors="replace"
    )
    emit("EXIT=" + str(result.returncode))
    emit(result.stdout.rstrip())
    if result.stderr:
        emit("STDERR:")
        emit(result.stderr.rstrip())
    if result.returncode:
        raise RuntimeError("Targeted tests failed")

    emit("")
    emit("===== RESULT =====")
    emit("RESULT=SUCCESS")
    emit("SOURCE_MODIFIED=NO")

except Exception:
    emit("")
    emit("RESULT=FAILED")
    emit(traceback.format_exc())
    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("REPORT=" + str(REPORT))
    print("RESULT=FAILED")
    sys.exit(1)

REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
print("REPORT=" + str(REPORT))
print("RESULT=SUCCESS")