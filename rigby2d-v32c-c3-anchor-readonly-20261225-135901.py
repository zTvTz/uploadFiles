import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
path = root / "src/rigby2d_agent/execution_controller.py"
source = path.read_text(encoding="utf-8-sig")
tree = ast.parse(source)
lines = source.splitlines()

print("FILE_SHA256=" + hashlib.sha256(path.read_bytes()).hexdigest())

cls = next(n for n in tree.body
           if isinstance(n, ast.ClassDef) and n.name == "ExecutionController")

for name in ("_make_loop", "_resume_unlocked", "run"):
    node = next(n for n in cls.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == name)
    print(f"\n===== METHOD {name} LINES {node.lineno}-{node.end_lineno} =====")

    if name == "_make_loop":
        start, end = node.lineno, node.end_lineno
    else:
        hits = [
            n for n in ast.walk(node)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "_make_loop"
        ]
        if not hits:
            print("NO _make_loop CALL")
            continue
        for hit in hits:
            start = max(node.lineno, hit.lineno - 5)
            end = min(node.end_lineno, hit.end_lineno + 5)
            print(f"\n--- CALL LINES {hit.lineno}-{hit.end_lineno} ---")
            print("\n".join(
                f"{i}: {lines[i-1]}" for i in range(start, end + 1)
            ))