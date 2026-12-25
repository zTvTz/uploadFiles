import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = []

def emit(value=""):
    OUT.append(str(value))

def inspect_file(rel, selected_methods=(), keyword_context=()):
    path = ROOT / rel
    emit("\n" + "=" * 100)
    emit("FILE: " + rel)

    if not path.is_file():
        emit("MISSING")
        return

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    emit("SHA256: " + hashlib.sha256(raw).hexdigest())
    emit("LINES: " + str(len(lines)))

    try:
        tree = ast.parse(source, filename=str(path))
        emit("AST: PASS")
    except SyntaxError as exc:
        emit("AST: FAIL " + repr(exc))
        return

    wanted = set(selected_methods)
    found = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in wanted:
                found.append(node)

    for node in sorted(found, key=lambda n: n.lineno):
        start = node.lineno
        end = getattr(node, "end_lineno", start)
        emit(f"\n--- METHOD {node.name}: lines {start}-{end} ---")
        excerpt = lines[start - 1:end]
        limit = 220
        for number, line in enumerate(excerpt[:limit], start):
            emit(f"{number:5}: {line}")
        if len(excerpt) > limit:
            emit(f"... truncated {len(excerpt) - limit} lines")

    if keyword_context:
        emit("\n--- KEYWORD CONTEXT ---")
        selected = set()
        for i, line in enumerate(lines):
            if any(word in line for word in keyword_context):
                for j in range(max(0, i - 3), min(len(lines), i + 5)):
                    selected.add(j)
        last = -2
        for i in sorted(selected):
            if i > last + 1:
                emit("...")
            emit(f"{i + 1:5}: {lines[i]}")
            last = i

def inspect_tests():
    test_dir = ROOT / "tests"
    patterns = [
        "*escalation*.py",
        "test_model_tier_coordinator.py",
        "test_model_runtime_config.py",
    ]
    paths = set()
    for pattern in patterns:
        paths.update(test_dir.glob(pattern))

    emit("\n" + "=" * 100)
    emit("TEST INVENTORY")
    for path in sorted(paths):
        raw = path.read_bytes()
        source = raw.decode("utf-8-sig")
        emit(f"\nFILE: {path.relative_to(ROOT)}")
        emit("SHA256: " + hashlib.sha256(raw).hexdigest())
        try:
            tree = ast.parse(source)
            emit("AST: PASS")
        except SyntaxError as exc:
            emit("AST: FAIL " + repr(exc))
            continue

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                emit(f"  {node.name} (line {node.lineno})")
            elif isinstance(node, ast.ClassDef):
                emit(f"  class {node.name} (line {node.lineno})")
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        emit(f"    {child.name} (line {child.lineno})")

        # Print test bodies only for the small, cross-layer-relevant files.
        if "test_tool_execution_escalation.py" in path.name:
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    start = node.lineno
                    end = getattr(node, "end_lineno", start)
                    emit(f"\n--- TEST {node.name}: lines {start}-{end} ---")
                    for number, line in enumerate(source.splitlines()[start-1:end], start):
                        emit(f"{number:5}: {line}")

inspect_file(
    "src/rigby2d_agent/model_tier_coordinator.py",
    selected_methods={
        "complete", "_complete_session_request", "_call_local",
        "_call_cloud", "_emit", "create_escalation_session"
    }
)
inspect_file(
    "src/rigby2d_agent/model_escalation_session.py",
    selected_methods={"complete", "request_escalation", "__init__"}
)
inspect_file(
    "src/rigby2d_agent/model_escalation_flow.py",
    selected_methods={"complete_with_model_escalation"}
)
inspect_file(
    "src/rigby2d_agent/tool_execution_loop.py",
    selected_methods={"__init__", "run"},
    keyword_context={
        "escalation_session", "MODEL_ESCALATION_TOOL_NAME",
        "complete_with_model_escalation", "tool_calls",
        "tool_calls_succeeded", "tool_calls_failed",
        "mcp_runtime"
    }
)
inspect_file(
    "src/rigby2d_agent/execution_controller.py",
    selected_methods={"_create_escalation_session", "_make_loop", "run", "_resume_unlocked"},
    keyword_context={
        "escalation_session", "record_step_progress",
        "transition_step", "manual_resume_authorized"
    }
)
inspect_tests()

report = "\n".join(OUT) + "\n"
print(report)
