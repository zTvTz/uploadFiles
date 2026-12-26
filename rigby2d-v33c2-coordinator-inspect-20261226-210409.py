from pathlib import Path
import ast
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    ("src/rigby2d_agent/model_tier_coordinator.py", [
        "ModelTierCoordinator", "create_escalation_session",
        "_complete_session_request", "cloud_endpoint", "usage_policy"
    ]),
    ("src/rigby2d_agent/model_escalation_session.py", [
        "ModelEscalationSession"
    ]),
    ("tests/test_model_escalation_session.py", [
        "make_coordinator", "test_session_starts_local_and_continues_on_cloud_after_acceptance",
        "test_local_only_session_never_escalates", "test_cloud_only_session_rejects_semantic_escalation"
    ]),
    ("tests/test_execution_controller.py", [
        "_make_interrupted_resume_task", "_authorize_resume", "_resume_controller"
    ]),
]

out = []
def emit(value=""):
    out.append(str(value))

for relative, names in targets:
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    tree = ast.parse(source, filename=relative)
    lines = source.splitlines()
    emit("=" * 96)
    emit(f"FILE={relative}")
    emit(f"SHA256={hashlib.sha256(raw).hexdigest()}")
    emit(f"BYTES={len(raw)}")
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
