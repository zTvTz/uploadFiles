import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
path = root / "tests/test_tool_execution_loop.py"
raw = path.read_bytes()
source = raw.decode("utf-8-sig")
lines = source.splitlines(keepends=True)
tree = ast.parse(source, filename=str(path))

out = [
    f"FILE: {path}",
    f"SHA256: {hashlib.sha256(raw).hexdigest()}",
    f"BYTES: {len(raw)}",
    "",
    "===== MODULE IMPORTS / GLOBALS =====",
]

for node in tree.body:
    if isinstance(node, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign)):
        out.append("".join(lines[node.lineno - 1:node.end_lineno]))

out.append("\n===== TOP-LEVEL CLASSES AND FUNCTIONS =====")

for node in tree.body:
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        out.append(
            f"\n### {type(node).__name__}: {node.name} "
            f"(lines {node.lineno}-{node.end_lineno})"
        )
        out.append("".join(lines[node.lineno - 1:node.end_lineno]))

report = "\n".join(out)
destination = Path(r"D:\杂物\uploadFiles") / "rigby2d-v32c-c2-tests-report.txt"
destination.write_text(report, encoding="utf-8")
print(report)
print(f"\nREPORT_PATH: {destination}")
