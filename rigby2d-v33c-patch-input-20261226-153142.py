import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = []

def emit(value=""):
    OUT.append(str(value))

def read(rel):
    p = ROOT / rel
    if not p.is_file():
        raise FileNotFoundError(str(p))
    return p.read_text(encoding="utf-8")

def show_lines(rel, start, end):
    lines = read(rel).splitlines()
    emit("")
    emit("=" * 100)
    emit(f"FILE {rel} SHA256 {hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()}")
    emit(f"LINES {start}-{min(end, len(lines))}")
    for n in range(start, min(end, len(lines)) + 1):
        emit(f"{n:5}: {lines[n-1]}")

def show_methods(rel, names):
    source = read(rel)
    tree = ast.parse(source)
    lines = source.splitlines()
    emit("")
    emit("=" * 100)
    emit(f"AST METHODS {rel}")
    emit(f"SHA256 {hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()}")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            emit(f"\n--- {node.name}: lines {node.lineno}-{node.end_lineno} ---")
            for n in range(node.lineno, node.end_lineno + 1):
                emit(f"{n:5}: {lines[n-1]}")

def show_test_file(rel):
    source = read(rel)
    emit("")
    emit("=" * 100)
    emit(f"COMPLETE TEST FILE {rel}")
    emit(f"SHA256 {hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()}")
    for n, line in enumerate(source.splitlines(), 1):
        emit(f"{n:5}: {line}")

# Imports and declarations establish the exact current module dependencies.
for rel, end in [
    ("src/rigby2d_agent/execution_controller.py", 90),
    ("src/rigby2d_agent/tool_execution_loop.py", 90),
    ("src/rigby2d_agent/model_escalation_session.py", 35),
]:
    show_lines(rel, 1, end)

# Exact methods and escalation control flow.
show_methods(
    "src/rigby2d_agent/execution_controller.py",
    {"__init__", "_create_escalation_session", "_make_loop", "_resume_unlocked", "run"},
)
show_methods(
    "src/rigby2d_agent/tool_execution_loop.py",
    {"__init__", "run"},
)
show_methods(
    "src/rigby2d_agent/model_escalation_session.py",
    {"__init__", "request_escalation", "complete"},
)

# Full test fixtures and assertions for the integration points being changed.
for rel in [
    "tests/test_execution_controller_escalation_session.py",
    "tests/test_tool_execution_escalation.py",
    "tests/test_model_escalation_integration.py",
]:
    show_test_file(rel)

emit("")
emit("=" * 100)
emit("READ ONLY INSPECTION COMPLETE")
emit("No project source or test files were modified.")

report = "\n".join(OUT) + "\n"
Path(r"D:\\杂物\\uploadFiles\\rigby2d-v33c-patch-input-20261226-153142.txt").write_text(report, encoding="utf-8")
print(report)
