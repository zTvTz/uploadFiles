import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    root / "src/rigby2d_agent/tool_execution_loop.py",
    root / "tests/test_tool_execution_loop.py",
    root / "tests/test_model_escalation_flow.py",
]

out = []
def emit(value=""):
    out.append(str(value))

for path in targets:
    emit("=" * 78)
    emit(f"FILE: {path.relative_to(root)}")
    if not path.is_file():
        emit("STATUS: MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    emit(f"SIZE: {len(raw)}")
    emit(f"SHA256: {hashlib.sha256(raw).hexdigest()}")

    if path.name == "tool_execution_loop.py":
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "ToolExecutionLoop":
                for member in node.body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if member.name in {"__init__", "run"}:
                            emit(f"\n--- {member.name} lines {member.lineno}-{member.end_lineno} ---")
                            emit("\n".join(source.splitlines()[member.lineno-1:member.end_lineno]))
    else:
        lines = source.splitlines()
        tree = ast.parse(source)
        selected = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = node.name.lower()
                if any(key in name for key in ("escalat", "mixed", "tool_call", "execution")):
                    selected.append((node.lineno, node.end_lineno, node.name))
        for start, end, name in sorted(set(selected)):
            emit(f"\n--- TEST {name} lines {start}-{end} ---")
            emit("\n".join(lines[start-1:end]))

        if not selected:
            emit("\n--- TEST FILE CONTENT ---")
            emit(source)

report = "\n".join(out) + "\n"
Path(r"D:\杂物\uploadFiles\rigby2d-v32c-c2-final-inspection.txt").write_text(
    report, encoding="utf-8"
)
print(report)
print(f"\nREPORT: {Path(r'D:\杂物\uploadFiles\rigby2d-v32c-c2-final-inspection.txt')}")
