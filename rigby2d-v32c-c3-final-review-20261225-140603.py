import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    root / "src/rigby2d_agent/execution_controller.py",
    root / "tests/test_execution_controller_escalation_session.py",
]

for path in targets:
    print("\n" + "=" * 80)
    print(path.relative_to(root))
    print("=" * 80)

    if not path.is_file():
        print("MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    print("SHA256=" + hashlib.sha256(raw).hexdigest())
    tree = ast.parse(source)
    lines = source.splitlines()

    if path.name == "execution_controller.py":
        cls = next(n for n in tree.body
                   if isinstance(n, ast.ClassDef)
                   and n.name == "ExecutionController")
        names = {
            "_create_escalation_session",
            "_make_loop",
            "_resume_unlocked",
            "run",
        }
        for node in cls.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in names:
                    print(f"\n--- {node.name} L{node.lineno}-{node.end_lineno} ---")
                    print("\n".join(lines[node.lineno-1:node.end_lineno]))
    else:
        print(source)
