from pathlib import Path
import ast
import hashlib
import sys
import traceback

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])

FILES = [
    "src/rigby2d_agent/tool_permissions.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/tool_validator.py",
    "src/rigby2d_agent/execution_controller.py",
    "tests/test_tool_execution_loop.py",
    "tests/test_task_verifier.py",
    "tests/test_tool_validator.py",
    "tests/test_v41_runtime_contract.py",
    "tests/test_mcp_annotations.py",
]

KEYWORDS = (
    "permission", "annotation", "schema", "drift", "refresh",
    "identity", "unknown", "read_only", "read-only", "destructive",
    "additionalProperties", "validate", "call_tool", "get_tool",
)

lines = []
def out(value=""):
    lines.append(str(value))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def inspect_file(relative):
    path = PROJECT / relative
    out("")
    out("=" * 100)
    out("FILE: " + relative)

    if not path.is_file():
        out("STATUS: MISSING")
        return

    data = path.read_bytes()
    source = data.decode("utf-8-sig")
    out("SHA256: " + digest(data))
    out("BYTES: " + str(len(data)))

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        out(f"AST_ERROR: {exc}")
        return

    definitions = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definitions.append(node)

    definitions.sort(key=lambda n: (n.lineno, n.col_offset))

    out("--- DEFINITIONS ---")
    for node in definitions:
        if isinstance(node, ast.ClassDef):
            out(f"CLASS line {node.lineno}: {node.name}")
        else:
            out(f"FUNCTION line {node.lineno}: {node.name}")

    if relative.endswith("test_v41_runtime_contract.py") or relative.endswith("test_tool_validator.py"):
        out("--- FULL TEST SOURCE ---")
        out(source)
        return

    if relative.endswith("tool_permissions.py"):
        out("--- FULL POLICY SOURCE ---")
        out(source)
        return

    out("--- SECURITY-RELEVANT SOURCE LINES ---")
    source_lines = source.splitlines()
    hits = []
    for index, line in enumerate(source_lines):
        lower = line.lower()
        if any(word.lower() in lower for word in KEYWORDS):
            hits.append(index)

    selected = set()
    for index in hits:
        for nearby in range(max(0, index - 3), min(len(source_lines), index + 5)):
            selected.add(nearby)

    previous = -2
    for index in sorted(selected):
        if index > previous + 1:
            out("...")
        out(f"{index + 1:5}: {source_lines[index]}")
        previous = index

for relative in FILES:
    try:
        inspect_file(relative)
    except Exception as exc:
        out(f"INSPECTION_ERROR {relative}: {type(exc).__name__}: {exc}")
        out(traceback.format_exc())

REPORT.parent.mkdir(parents=True, exist_ok=True)
REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("REPORT=" + str(REPORT))
print("FILES_INSPECTED=" + str(len(FILES)))
