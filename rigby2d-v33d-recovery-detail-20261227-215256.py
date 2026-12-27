import ast
import hashlib
import pathlib
import sys

project = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])

targets = {
    "src/rigby2d_agent/task_state.py": {
        "recover_interrupted",
        "transition_task",
    },
    "src/rigby2d_agent/execution_controller.py": {
        "_resume_unlocked",
    },
}

out = [
    "V3.3-D RECOVERY DETAIL",
    f"Project: {project}",
    "Read-only: True",
    "",
]

for rel, names in targets.items():
    path = project / rel
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    lines = source.splitlines()

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    out += ["=" * 88, f"FILE: {rel}", f"SHA256: {digest}", ""]

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            out.append(f"SYMBOL: {node.name} lines {node.lineno}-{node.end_lineno}")
            start = max(1, node.lineno - 3)
            end = min(len(lines), node.end_lineno + 3)
            for n in range(start, end + 1):
                out.append(f"{n:5}: {lines[n - 1]}")
            out.append("")

report.write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out))
print(f"\nREPORT_PATH={report}")
