import ast
import hashlib
import inspect
import sys
from pathlib import Path

root = Path.cwd()
targets = [
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/task_understanding.py",
    "src/rigby2d_agent/dynamic_planner.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/model_escalation_session.py",
    "tests/test_execution_controller.py",
    "tests/test_model_tier_integration.py",
]

out = []
def emit(value=""):
    out.append(str(value))

def show_class_methods(source, tree, class_name, names):
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if child.name in names:
                        emit(f"\n--- {class_name}.{child.name} L{child.lineno}-{child.end_lineno} ---")
                        emit(ast.get_source_segment(source, child))

def show_functions(source, tree, names):
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in names:
                emit(f"\n--- {node.name} L{node.lineno}-{node.end_lineno} ---")
                emit(ast.get_source_segment(source, node))

emit("V3.2-C3 CONTROLLER INTEGRATION INSPECTION")
emit(f"ROOT: {root}")
emit(f"PYTHON: {sys.version}")

for relative in targets:
    path = root / relative
    emit("\n" + "=" * 88)
    emit(f"FILE: {relative}")
    if not path.is_file():
        emit("STATUS: MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    emit(f"SIZE: {len(raw)}")
    emit(f"SHA256: {hashlib.sha256(raw).hexdigest()}")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        emit(f"AST ERROR: {exc}")
        continue

    if relative.endswith("execution_controller.py"):
        show_class_methods(source, tree, "ExecutionController", {
            "__init__", "_make_loop", "_resume_unlocked", "run"
        })
    elif relative.endswith("task_understanding.py"):
        show_class_methods(source, tree, "TaskUnderstanding", {"understand"})
    elif relative.endswith("dynamic_planner.py"):
        show_class_methods(source, tree, "DynamicPlanner", {
            "_request_plan", "plan", "replan"
        })
    elif relative.endswith("tool_execution_loop.py"):
        show_class_methods(source, tree, "ToolExecutionLoop", {"__init__"})
    elif relative.endswith("model_escalation_session.py"):
        show_class_methods(source, tree, "ModelEscalationSession", {
            "__init__", "complete", "request_escalation"
        })
    else:
        emit("--- controller/escalation wiring references ---")
        for number, line in enumerate(source.splitlines(), 1):
            if any(term in line.lower() for term in (
                "executioncontroller", "execution_loop_factory",
                "escalation_session", "task_understanding",
                "dynamic_planner", "create_escalation_session"
            )):
                emit(f"{number}: {line}")

report = Path(sys.argv[1])
report.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"REPORT: {report}")
print(f"REPORT SHA256: {hashlib.sha256(report.read_bytes()).hexdigest()}")
