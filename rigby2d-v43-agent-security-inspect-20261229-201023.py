import ast
import hashlib
import subprocess
import sys
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(sys.argv[1])

TARGETS = [
    "src/rigby2d_agent/tool_permissions.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/tool_validator.py",
    "tests/test_tool_execution_loop.py",
    "tests/test_task_verifier.py",
    "tests/test_v41_runtime_contract.py",
]

KEYWORDS = (
    "permission", "read_only", "destructive", "expected_schema",
    "call_tool", "schema", "drift", "annotation", "unknown",
    "MCPRuntime", "TaskVerifier", "ToolExecutionLoop",
)

lines = []
def emit(value=""):
    lines.append(str(value))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

emit("RIGBY2D V4.3 AGENT SECURITY INSPECTION")
emit("Project: " + str(PROJECT))
emit("Python: " + sys.version.replace("\n", " "))
emit("")

for relative in TARGETS:
    path = PROJECT / relative
    emit("=" * 88)
    emit("FILE: " + relative)
    emit("=" * 88)

    if not path.is_file():
        emit("MISSING")
        emit("")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    emit("SHA256: " + sha(path))
    emit("BYTES: " + str(len(raw)))

    try:
        tree = ast.parse(source)
    except Exception as exc:
        emit("AST ERROR: " + repr(exc))
        emit("")
        continue

    emit("DECLARATIONS:")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            emit(
                "{} lines {}-{}".format(
                    node.name, node.lineno, getattr(node, "end_lineno", node.lineno)
                )
            )

    emit("")
    emit("RELEVANT SOURCE LINES:")
    source_lines = source.splitlines()
    selected = set()

    for index, line in enumerate(source_lines):
        if any(word.lower() in line.lower() for word in KEYWORDS):
            for number in range(max(0, index - 3), min(len(source_lines), index + 5)):
                selected.add(number)

    previous = -2
    for number in sorted(selected):
        if number > previous + 1:
            emit("...")
        emit("{:5d}: {}".format(number + 1, source_lines[number]))
        previous = number

    emit("")

emit("=" * 88)
emit("GIT WORKTREE SUMMARY")
emit("=" * 88)

try:
    result = subprocess.run(
        ["git", "status", "--short"],
        cwd=str(PROJECT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    emit("EXIT: " + str(result.returncode))
    emit(result.stdout.rstrip() or "(clean status output)")
    if result.stderr:
        emit("STDERR: " + result.stderr.rstrip())
except Exception as exc:
    emit("GIT STATUS ERROR: " + repr(exc))

OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("REPORT=" + str(OUTPUT))
print("RESULT=SUCCESS")
