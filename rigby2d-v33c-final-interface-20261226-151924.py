from pathlib import Path
import ast
import hashlib
import inspect
import sys

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(sys.argv[1])
FILES = [
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/model_escalation_session.py",
    "src/rigby2d_agent/model_escalation_handoff.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "tests/test_execution_controller.py",
    "tests/test_execution_controller_escalation_session.py",
    "tests/test_model_escalation_handoff.py",
    "tests/test_model_escalation_integration.py",
]

def emit(text=""):
    OUT.write_text(OUT.read_text(encoding="utf-8") + str(text) + "\n",
                   encoding="utf-8") if OUT.exists() else OUT.write_text(
                       str(text) + "\n", encoding="utf-8")

OUT.write_text("V3.3-C FINAL INTERFACE INSPECTION\n", encoding="utf-8")

for rel in FILES:
    path = ROOT / rel
    if not path.is_file():
        emit(f"\nMISSING: {rel}")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    emit("\n" + "=" * 90)
    emit(f"FILE: {rel}")
    emit(f"SHA256: {hashlib.sha256(raw).hexdigest()}")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        emit(f"AST ERROR: {exc}")
        continue

    lines = source.splitlines()
    wanted = {
        "execution_controller.py": {
            "__init__", "_create_escalation_session", "_make_loop",
            "execute", "run", "_execute_unlocked", "_resume_unlocked",
        },
        "model_escalation_session.py": {
            "__init__", "request_escalation", "complete",
        },
        "model_escalation_handoff.py": {
            "__init__", "create", "load", "claim", "renew_claim",
            "reclaim_expired", "complete", "abandon",
        },
        "tool_execution_loop.py": {"__init__", "run"},
    }.get(path.name, set())

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name not in wanted:
                continue
            if node.col_offset > 8:
                continue
            emit(f"\nMETHOD {node.name} lines {node.lineno}-{node.end_lineno}")
            emit("\n".join(lines[node.lineno-1:node.end_lineno]))

    if path.name == "model_escalation_handoff.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in {
                "ModelEscalationHandoff", "ModelEscalationHandoffStore"
            }:
                emit(f"\nCLASS {node.name} lines {node.lineno}-{node.end_lineno}")
                emit("\n".join(lines[node.lineno-1:node.end_lineno]))

    if path.name.startswith("test_"):
        emit("\nTEST NAMES")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("test_"):
                    emit(f"{node.name}: lines {node.lineno}-{node.end_lineno}")

emit("\nINSPECTION COMPLETE. READ ONLY; NO SOURCE FILES MODIFIED.")
print(OUT)
