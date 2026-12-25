from __future__ import annotations

import ast
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])

SOURCE_TARGETS = [
    "src/rigby2d_agent/llm_client.py",
    "src/rigby2d_agent/model_escalation.py",
    "src/rigby2d_agent/model_escalation_session.py",
    "src/rigby2d_agent/model_tier_coordinator.py",
    "src/rigby2d_agent/model_runtime_config.py",
    "src/rigby2d_agent/task_understanding.py",
    "src/rigby2d_agent/dynamic_planner.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/execution_controller.py",
]

TEST_TARGETS = [
    "tests/test_task_understanding.py",
    "tests/test_dynamic_planner.py",
    "tests/test_tool_execution_loop.py",
    "tests/test_execution_controller.py",
    "tests/test_model_escalation.py",
    "tests/test_model_escalation_session.py",
    "tests/test_model_tier_coordinator.py",
    "tests/test_model_runtime_config.py",
]

METHODS = {
    "task_understanding.py": {
        "TaskUnderstanding": {
            "__init__", "understand"
        }
    },
    "dynamic_planner.py": {
        "DynamicPlanner": {
            "__init__", "plan", "replan", "_request_plan"
        }
    },
    "tool_execution_loop.py": {
        "ToolExecutionLoop": {
            "__init__", "run"
        }
    },
    "execution_controller.py": {
        "ExecutionController": {
            "__init__", "_make_loop", "run", "_resume_unlocked"
        }
    },
    "model_tier_coordinator.py": {
        "ModelTierCoordinator": {
            "__init__", "_emit", "_call_cloud",
            "_complete_session_request", "complete",
            "create_escalation_session"
        }
    },
    "model_escalation_session.py": {
        "ModelEscalationSession": {
            "__init__", "complete", "request_escalation",
            "_emit"
        }
    },
    "model_runtime_config.py": {
        "ModelRuntimeConfig": {"__post_init__"},
    },
}

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def line_range(node):
    return getattr(node, "lineno", 1), getattr(node, "end_lineno", 1)

def extract_node(lines, node):
    start, end = line_range(node)
    return "\n".join(
        f"{number:5d}: {lines[number - 1]}"
        for number in range(start, end + 1)
    )

def emit(text=""):
    OUTPUT.append(str(text))

def inspect_source(relative):
    path = ROOT / relative
    emit("=" * 100)
    emit(f"SOURCE: {relative}")

    if not path.is_file():
        emit("STATUS: MISSING")
        return

    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    emit(f"SHA256: {sha256(raw)}")
    emit(f"SIZE: {len(raw)} bytes")
    emit(f"LINES: {len(lines)}")

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        emit(f"AST ERROR: {exc}")
        return

    emit("\n--- MODULE IMPORTS ---")
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            emit(extract_node(lines, node))

    emit("\n--- TOP-LEVEL DECLARATIONS ---")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            emit(f"{node.__class__.__name__}: {node.name} lines {node.lineno}-{node.end_lineno}")

    wanted = METHODS.get(path.name, {})
    if wanted:
        emit("\n--- SELECTED IMPLEMENTATION METHODS ---")
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            names = wanted.get(node.name)
            if not names:
                continue
            emit(f"\n### CLASS {node.name} lines {node.lineno}-{node.end_lineno}")
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if member.name in names:
                        emit(extract_node(lines, member))
                        emit("")

    if path.name == "llm_client.py":
        emit("\n--- LLM DATACLASS / PROTOCOL DEFINITIONS ---")
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in {
                "LLMMessage", "LLMRequest", "LLMResponse", "LLMClient"
            }:
                emit(extract_node(lines, node))
                emit("")

    if path.name == "model_runtime_config.py":
        emit("\n--- RUNTIME BUILDER FUNCTIONS ---")
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if "build_model" in node.name or "coordinator" in node.name:
                    emit(extract_node(lines, node))
                    emit("")

def inspect_tests(relative):
    path = ROOT / relative
    emit("=" * 100)
    emit(f"TEST INVENTORY: {relative}")

    if not path.is_file():
        emit("STATUS: MISSING")
        return

    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    emit(f"SHA256: {sha256(raw)}")
    emit(f"SIZE: {len(raw)} bytes")
    emit(f"LINES: {len(lines)}")

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        emit(f"AST ERROR: {exc}")
        return

    tests = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                tests.append(node)

    tests.sort(key=lambda n: n.lineno)
    emit(f"TEST COUNT: {len(tests)}")
    for node in tests:
        decorators = []
        for decorator in node.decorator_list:
            try:
                decorators.append(ast.unparse(decorator))
            except Exception:
                decorators.append("<decorator>")
        suffix = f" decorators={decorators}" if decorators else ""
        emit(f"{node.lineno:5d}-{node.end_lineno:5d}: {node.name}{suffix}")

    keywords = (
        "escalat", "tool_call", "tool_calls", "LLMRequest",
        "TaskUnderstanding", "DynamicPlanner", "ExecutionController",
        "ToolExecutionLoop", "mixed", "context", "message",
        "cancel", "permission", "side_effect"
    )
    selected = [
        node for node in tests
        if any(word in node.name.lower() for word in keywords)
    ]

    emit("\n--- SELECTED TEST BODIES ---")
    for node in selected:
        emit(extract_node(lines, node))
        emit("")

def main():
    if not ROOT.is_dir():
        raise RuntimeError(f"Project not found: {ROOT}")

    OUTPUT.append("RIGBY2D V3.2-C INTEGRATION READ-ONLY INSPECTION")
    OUTPUT.append(f"Project: {ROOT}")
    OUTPUT.append(f"Report: {REPORT}")
    OUTPUT.append("No project files will be modified.")
    OUTPUT.append("")

    for relative in SOURCE_TARGETS:
        inspect_source(relative)

    for relative in TEST_TARGETS:
        inspect_tests(relative)

    OUTPUT.append("=" * 100)
    OUTPUT.append("SESSION / ESCALATION REFERENCES")
    for relative in SOURCE_TARGETS + TEST_TARGETS:
        path = ROOT / relative
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except Exception:
            continue
        matches = []
        for number, line in enumerate(lines, 1):
            if any(token in line.lower() for token in (
                "create_escalation_session",
                "modelescalationsession",
                "request_model_escalation",
                "request_escalation",
                "_complete_session_request",
            )):
                matches.append((number, line.strip()))
        if matches:
            OUTPUT.append(f"\n{relative}")
            for number, line in matches:
                OUTPUT.append(f"{number:5d}: {line}")

    OUTPUT.append("\n" + "=" * 100)
    OUTPUT.append("GIT STATUS -- READ ONLY")
    result = subprocess.run(
        ["git", "status", "--short"],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    OUTPUT.append(result.stdout.rstrip())
    OUTPUT.append(f"GIT STATUS EXIT: {result.returncode}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(OUTPUT) + "\n", encoding="utf-8")
    print("\n".join(OUTPUT))
    print(f"\nREPORT SAVED: {REPORT}")

OUTPUT = []
if __name__ == "__main__":
    main()