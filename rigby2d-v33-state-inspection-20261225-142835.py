import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
SRC = ROOT / "src" / "rigby2d_agent"
REPORT = Path(__import__("sys").argv[1])

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def source_segment(lines, node):
    return "".join(lines[node.lineno - 1:node.end_lineno])

def emit(text=""):
    output.append(str(text))

output = []
emit("RIGBY2D V3.3 TASK STATE / RECOVERY INSPECTION")
emit(f"PROJECT: {ROOT}")
emit()

files = sorted(SRC.glob("*.py"))
records = []

for path in files:
    try:
        text = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(text, filename=str(path))
    except Exception as exc:
        emit(f"AST ERROR: {path.name}: {type(exc).__name__}: {exc}")
        continue

    lines = text.splitlines(keepends=True)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            method_names = {
                item.name for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            relevant = (
                "TaskState" in node.name
                or "TaskStore" in node.name
                or "StateStore" in node.name
                or bool(method_names.intersection({
                    "record_step_progress",
                    "transition_step",
                    "transition_task",
                    "recover_interrupted",
                    "load",
                    "save",
                    "create",
                    "get",
                    "compare_and_swap",
                }))
            )
            if relevant:
                records.append((path, lines, node, method_names))

emit("=== SOURCE FILE HASHES ===")
targets = [
    "execution_controller.py",
    "model_escalation.py",
    "model_escalation_session.py",
    "model_escalation_flow.py",
    "model_audit.py",
]
for name in targets:
    path = SRC / name
    if path.exists():
        emit(f"{name} SHA256 {sha(path)}")
emit()

emit("=== TASK STATE / STORE CLASS INVENTORY ===")
for path, lines, node, methods in records:
    emit(f"\n--- {path.relative_to(ROOT)} :: class {node.name} lines {node.lineno}-{node.end_lineno} ---")
    emit("METHODS: " + ", ".join(sorted(methods)))
    emit(source_segment(lines, node))

emit("\n=== EXECUTION CONTROLLER RECOVERY ANCHORS ===")
controller = SRC / "execution_controller.py"
if controller.exists():
    text = controller.read_text(encoding="utf-8-sig")
    tree = ast.parse(text, filename=str(controller))
    lines = text.splitlines(keepends=True)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "ExecutionController":
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in {
                    "_create_escalation_session",
                    "_resume_unlocked",
                    "run",
                    "_make_loop",
                }:
                    emit(f"\n--- {item.name} lines {item.lineno}-{item.end_lineno} ---")
                    emit(source_segment(lines, item))

emit("\n=== ESCALATION SESSION / AUDIT DEFINITIONS ===")
for name in ("model_escalation.py", "model_escalation_session.py", "model_audit.py"):
    path = SRC / name
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(text, filename=str(path))
    lines = text.splitlines(keepends=True)
    emit(f"\n--- {name} ---")
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if any(word in node.name for word in ("Escalation", "Audit", "TaskState")):
                emit(source_segment(lines, node))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(word in node.name for word in ("audit", "escalation", "serialize")):
                emit(source_segment(lines, node))

emit("\n=== TEST INVENTORY ===")
TESTS = ROOT / "tests"
for path in sorted(TESTS.glob("test_*.py")):
    try:
        text = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(text, filename=str(path))
    except Exception:
        continue
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(
            key in node.name.lower() for key in ("taskstate", "store", "recovery", "resume", "executioncontroller")
        ):
            names.append(f"class {node.name}@{node.lineno}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
            key in node.name.lower() for key in ("task_state", "recover", "resume", "compare_and_swap", "persistence")
        ):
            names.append(f"{node.name}@{node.lineno}")
    if names:
        emit(f"{path.name}: " + "; ".join(sorted(set(names))))

REPORT.write_text("\n".join(output) + "\n", encoding="utf-8")
print(f"REPORT: {REPORT}")
print(f"REPORT_BYTES: {REPORT.stat().st_size}")
print(f"SCANNED_SOURCE_FILES: {len(files)}")
