from pathlib import Path
import ast
import hashlib
import sys

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:\杂物\uploadFiles\rigby2d-v33c2-source-inspect-20261226-203737.txt")

TARGETS = {
    "src/rigby2d_agent/execution_controller.py": {
        "ExecutionController": {
            "__init__", "_create_escalation_session", "_make_loop",
            "_resume_unlocked", "resume", "run",
        }
    },
    "src/rigby2d_agent/model_escalation_session.py": {
        "ModelEscalationSession": None,
    },
    "src/rigby2d_agent/model_escalation_handoff.py": {
        "ModelEscalationHandoff": None,
        "ModelEscalationHandoffStore": None,
    },
    "src/rigby2d_agent/tool_execution_loop.py": {
        "ToolExecutionLoop": {"__init__", "_run_round"},
    },
}

TESTS = [
    "tests/test_execution_controller.py",
    "tests/test_execution_controller_escalation_session.py",
    "tests/test_model_escalation_handoff.py",
    "tests/test_model_escalation_session.py",
    "tests/test_tool_execution_escalation.py",
]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def emit(text=""):
    output.append(str(text))

def extract_class(path, source, tree, class_name, methods):
    nodes = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == class_name
    ]
    if len(nodes) != 1:
        emit(f"CLASS {class_name}: occurrences={len(nodes)}")
        return

    node = nodes[0]
    selected = []
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if methods is None or child.name in methods:
                selected.append(child)

    emit(f"\n--- CLASS {class_name} ({node.lineno}-{node.end_lineno}) ---")
    for method in selected:
        emit(f"\n### {method.name} ({method.lineno}-{method.end_lineno})")
        for number in range(method.lineno, method.end_lineno + 1):
            emit(f"{number:5}: {source_lines[number - 1]}")

output = []
emit("RIGBY2D V3.3-C2 SOURCE INSPECTION")
emit(f"PROJECT={ROOT}")

for relative, classes in TARGETS.items():
    path = ROOT / relative
    emit("\n" + "=" * 90)
    emit(f"FILE={relative}")
    if not path.is_file():
        emit("STATUS=MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    source_lines = source.splitlines()
    emit(f"SHA256={sha(raw)}")
    emit(f"BYTES={len(raw)}")

    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        emit(f"AST_ERROR={exc}")
        continue

    for class_name, methods in classes.items():
        extract_class(path, source, tree, class_name, methods)

for relative in TESTS:
    path = ROOT / relative
    emit("\n" + "=" * 90)
    emit(f"TEST_FILE={relative}")
    if not path.is_file():
        emit("STATUS=MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    source_lines = source.splitlines()
    emit(f"SHA256={sha(raw)}")
    emit(f"BYTES={len(raw)}")

    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        emit(f"AST_ERROR={exc}")
        continue

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = node.name.lower()
            if any(token in name for token in (
                "resume", "handoff", "escalat", "interrupt", "recover"
            )):
                emit(f"\n### TEST {node.name} ({node.lineno}-{node.end_lineno})")
                for number in range(node.lineno, node.end_lineno + 1):
                    emit(f"{number:5}: {source_lines[number - 1]}")

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            selected = []
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = child.name.lower()
                    if any(token in name for token in (
                        "resume", "handoff", "escalat", "interrupt", "recover"
                    )):
                        selected.append(child)
            for child in selected:
                emit(f"\n### TEST CLASS {node.name}.{child.name} ({child.lineno}-{child.end_lineno})")
                for number in range(child.lineno, child.end_lineno + 1):
                    emit(f"{number:5}: {source_lines[number - 1]}")

OUT.write_text("\n".join(output) + "\n", encoding="utf-8")
print(f"REPORT={OUT}")
print(f"FILES_INSPECTED={len(TARGETS) + len(TESTS)}")
