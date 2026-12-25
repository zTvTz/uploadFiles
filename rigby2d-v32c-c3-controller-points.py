import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
path = root / "src/rigby2d_agent/execution_controller.py"
raw = path.read_bytes()
source = raw.decode("utf-8-sig")
lines = source.splitlines(keepends=True)
tree = ast.parse(source)

print("FILE:", path)
print("SHA256:", hashlib.sha256(raw).hexdigest())

targets = {"__init__", "_make_loop", "run", "_resume_unlocked"}

for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "ExecutionController":
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if item.name in targets:
                    print(f"\n===== {item.name}: {item.lineno}-{item.end_lineno} =====")
                    if item.name in {"__init__", "_make_loop"}:
                        print("".join(lines[item.lineno-1:item.end_lineno]))
                    else:
                        for child in ast.walk(item):
                            if isinstance(child, (ast.Call, ast.Await)):
                                segment = ast.get_source_segment(source, child)
                                if segment and any(k in segment for k in (
                                    "task_understanding.understand",
                                    "dynamic_planner.plan",
                                    "dynamic_planner.replan",
                                    "execution_loop_factory",
                                    "self._make_loop",
                                    "ToolExecutionLoop",
                                )):
                                    start = max(1, child.lineno - 5)
                                    end = min(len(lines), child.end_lineno + 8)
                                    print(f"\n--- lines {start}-{end} ---")
                                    print("".join(lines[start-1:end]))
