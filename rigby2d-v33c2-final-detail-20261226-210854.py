from pathlib import Path
import ast
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    ("src/rigby2d_agent/model_escalation_handoff.py",
     ["ModelEscalationHandoff", "ModelEscalationHandoffStore"]),
    ("src/rigby2d_agent/execution_controller.py",
     ["_resume_unlocked"]),
    ("src/rigby2d_agent/model_escalation.py",
     ["ModelUsagePolicy"]),
]

out = []
def emit(value=""):
    out.append(str(value))

for relative, names in targets:
    path = root / relative
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source, filename=relative)

    emit("=" * 90)
    emit(f"FILE={relative}")
    emit(f"SHA256={hashlib.sha256(raw).hexdigest()}")

    if relative.endswith("execution_controller.py"):
        emit("--- IMPORTS ---")
        for i, line in enumerate(lines[:87], 1):
            emit(f"{i:5}: {line}")

    wanted = set(names)
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in wanted:
                start = node.lineno
                end = getattr(node, "end_lineno", node.lineno)

                if node.name == "_resume_unlocked":
                    # Only the resume execution loop, not the already-reviewed
                    # authorization validation.
                    start = max(start, 565)
                    end = min(end, 777)

                emit(f"\n--- {node.name} LINES {start}-{end} ---")
                for number in range(start, end + 1):
                    emit(f"{number:5}: {lines[number-1]}")

    if relative.endswith("model_escalation.py"):
        emit("\n--- ENUM / POLICY DEFINITIONS ---")
        for i, line in enumerate(lines, 1):
            if "class ModelUsagePolicy" in line:
                for number in range(i, min(i + 15, len(lines)) + 1):
                    emit(f"{number:5}: {lines[number-1]}")

Report = Path(__file__).with_suffix(".txt")
Report.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"REPORT={Report}")
