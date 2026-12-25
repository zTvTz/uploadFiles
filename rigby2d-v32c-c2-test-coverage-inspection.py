import ast
import hashlib
import subprocess
import sys
from pathlib import Path

root = Path.cwd()
targets = [
    root / "tests" / "test_tool_execution_loop.py",
    root / "tests" / "test_model_escalation_flow.py",
    root / "tests" / "test_model_escalation_session.py",
]

lines = []
def out(value=""):
    lines.append(str(value))

out("C2 TEST COVERAGE INSPECTION")
out(f"PROJECT: {root}")
out(f"PYTHON: {sys.version}")
out()

for path in targets:
    out("=" * 78)
    out(f"FILE: {path.relative_to(root)}")
    if not path.is_file():
        out("STATUS: MISSING")
        continue

    data = path.read_bytes()
    source = data.decode("utf-8-sig")
    out(f"SIZE: {len(data)}")
    out(f"SHA256: {hashlib.sha256(data).hexdigest()}")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        out(f"AST ERROR: {exc}")
        continue

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out(f"IMPORT L{node.lineno}: {ast.get_source_segment(source, node)}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out(f"FUNCTION L{node.lineno}: {node.name}")

    if path.name == "test_tool_execution_loop.py":
        out("--- escalation-related source lines ---")
        for number, line in enumerate(source.splitlines(), 1):
            if any(term in line.lower() for term in (
                "escalat", "mixed", "request_model_escalation"
            )):
                out(f"{number}: {line}")

out()
out("=" * 78)
out("PYTEST COLLECTION: escalation-related tests")
cmd = [
    str(root / ".venv" / "Scripts" / "python.exe"),
    "-m", "pytest", "--collect-only", "-q",
    "tests", "-k", "escalat",
]
proc = subprocess.run(
    cmd, cwd=root, text=True,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
)
out(f"EXIT CODE: {proc.returncode}")
out(proc.stdout)

out()
out("=" * 78)
out("PYTEST COLLECTION: tool execution loop tests")
cmd = [
    str(root / ".venv" / "Scripts" / "python.exe"),
    "-m", "pytest", "--collect-only", "-q",
    "tests/test_tool_execution_loop.py",
]
proc = subprocess.run(
    cmd, cwd=root, text=True,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
)
out(f"EXIT CODE: {proc.returncode}")
out(proc.stdout)

report = Path(sys.argv[1])
report.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"REPORT: {report}")
print(f"REPORT SHA256: {hashlib.sha256(report.read_bytes()).hexdigest()}")
