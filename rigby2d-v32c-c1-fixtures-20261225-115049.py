from pathlib import Path
import ast
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    "tests/test_task_understanding.py",
    "tests/test_dynamic_planner.py",
]
out = []
for rel in targets:
    p = root / rel
    raw = p.read_bytes()
    src = raw.decode("utf-8-sig")
    lines = src.splitlines()
    tree = ast.parse(src)
    out += ["=" * 90, rel, f"SHA256: {hashlib.sha256(raw).hexdigest()}"]
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if isinstance(node, ast.ClassDef) or node.name in {
                "make_payload", "make_response", "run_understanding",
                "FakeLLM", "planner_for", "make_task", "run",
            }:
                out.append(f"\n--- {node.name}: lines {node.lineno}-{node.end_lineno} ---")
                out.extend(
                    f"{i:5d}: {lines[i-1]}"
                    for i in range(node.lineno, node.end_lineno + 1)
                )
    out.append("")
Path(__import__("sys").argv[1]).write_text(
    "\n".join(out) + "\n", encoding="utf-8"
)
print("\n".join(out))