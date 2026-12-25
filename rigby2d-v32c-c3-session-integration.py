import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/task_understanding.py",
    "src/rigby2d_agent/dynamic_planner.py",
    "src/rigby2d_agent/model_escalation_session.py",
]

for rel in targets:
    path = root / rel
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)

    print("\n" + "=" * 78)
    print("FILE:", rel)
    print("SHA256:", hashlib.sha256(raw).hexdigest())

    wanted = {
        "execution_controller.py": {
            "__init__", "run", "_resume_unlocked", "_make_loop"
        },
        "task_understanding.py": {"__init__", "understand"},
        "dynamic_planner.py": {"__init__", "_request_plan", "plan", "replan"},
        "model_escalation_session.py": {
            "__init__", "complete", "request_escalation"
        },
    }[path.name]

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name in wanted:
                        print(f"\n--- {node.name}.{item.name} "
                              f"({item.lineno}-{item.end_lineno}) ---")
                        print("".join(lines[item.lineno-1:item.end_lineno]))
