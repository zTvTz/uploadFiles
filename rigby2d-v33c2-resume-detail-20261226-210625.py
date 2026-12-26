from pathlib import Path
import ast
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    ("src/rigby2d_agent/execution_controller.py", [
        "_create_escalation_session", "_resume_unlocked", "_make_loop",
        "__init__"
    ]),
    ("src/rigby2d_agent/model_escalation_handoff.py", [
        "ModelEscalationHandoffError", "ModelEscalationHandoffStore"
    ]),
    ("src/rigby2d_agent/model_escalation.py", [
        "ModelEscalationRequest", "ModelEscalationEvent", "ModelUsagePolicy"
    ]),
    ("tests/test_execution_controller_escalation_session.py", []),
    ("tests/test_execution_controller.py", [
        "test_resume", "_make_interrupted_resume_task",
        "_resume_controller", "_authorize_resume"
    ]),
    ("tests/test_model_escalation_session.py", [
        "make_coordinator", "make_escalation_request",
        "test_session_starts_local_and_continues_on_cloud_after_acceptance"
    ]),
]

out = []
def emit(value=""):
    out.append(str(value))

for relative, names in targets:
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    emit("=" * 100)
    emit(f"FILE={relative}")
    emit(f"SHA256={hashlib.sha256(raw).hexdigest()}")
    emit(f"BYTES={len(raw)}")

    lines = source.splitlines()
    if not names:
        emit("--- IMPORTS / FIXTURES / TESTS ---")
        for number, line in enumerate(lines[:min(len(lines), 520)], 1):
            emit(f"{number:5}: {line}")
        continue

    tree = ast.parse(source, filename=relative)
    wanted = set(names)
    found = set()

    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in wanted:
                found.add(node.name)
                start = node.lineno
                end = getattr(node, "end_lineno", node.lineno)
                emit(f"\n--- {node.name} LINES {start}-{end} ---")
                for number in range(start, end + 1):
                    emit(f"{number:5}: {lines[number-1]}")

            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if child.name in wanted:
                            found.add(child.name)
                            start = child.lineno
                            end = getattr(child, "end_lineno", child.lineno)
                            emit(f"\n--- {node.name}.{child.name} LINES {start}-{end} ---")
                            for number in range(start, end + 1):
                                emit(f"{number:5}: {lines[number-1]}")

    emit(f"\nFOUND={sorted(found)}")
    emit(f"MISSING={sorted(wanted-found)}")

Report = Path(__file__).with_suffix(".txt")
Report.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"REPORT={Report}")
