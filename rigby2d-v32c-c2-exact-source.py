import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
path = root / "src/rigby2d_agent/tool_execution_loop.py"
raw = path.read_bytes()
source = raw.decode("utf-8-sig")
lines = source.splitlines(keepends=True)
tree = ast.parse(source)

print("SHA256:", hashlib.sha256(raw).hexdigest())

for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "ToolExecutionLoop":
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if item.name in ("__init__", "run"):
                    print(f"\n===== {item.name}: lines {item.lineno}-{item.end_lineno} =====")
                    print("".join(lines[item.lineno-1:item.end_lineno]))

