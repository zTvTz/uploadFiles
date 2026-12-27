import ast
import hashlib
import pathlib
import sys
import traceback

project = pathlib.Path(sys.argv[1])
report = pathlib.Path(sys.argv[2])
targets = [
    "authorize_interrupted_task_resume",
    "authorize_interrupted_step_retry",
    "_authorize_resume",
]

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

lines = []
lines.append("V3.3-D AUTHORIZATION API INSPECTION")
lines.append(f"Project: {project}")
lines.append("Read-only: True")
lines.append("")

matches = []
for root_name in ("src", "tests"):
    root = project / root_name
    if not root.exists():
        continue
    for path in root.rglob("*.py"):
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
        except Exception:
            continue

        found = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in targets:
                    found.append(node)

        if found:
            matches.append((path, source, found))

for path, source, nodes in matches:
    lines.append("=" * 88)
    lines.append(f"FILE: {path.relative_to(project)}")
    lines.append(f"SHA256: {sha256(path)}")
    source_lines = source.splitlines()

    for node in sorted(nodes, key=lambda n: n.lineno):
        lines.append("")
        lines.append(
            f"SYMBOL: {node.name} lines {node.lineno}-{node.end_lineno}"
        )
        start = max(1, node.lineno - 3)
        end = min(len(source_lines), node.end_lineno + 3)
        for number in range(start, end + 1):
            lines.append(f"{number:5}: {source_lines[number - 1]}")

lines.append("")
lines.append("=" * 88)
lines.append("AUTHORIZATION CALL SITES")
for path, source, nodes in matches:
    if path.parts[-2] != "tests":
        continue
    source_lines = source.splitlines()
    for index, line in enumerate(source_lines, 1):
        if "_authorize_resume(" in line or "authorize_interrupted_task_resume(" in line:
            start = max(1, index - 5)
            end = min(len(source_lines), index + 12)
            lines.append(f"\n{path.relative_to(project)}:{index}")
            for number in range(start, end + 1):
                lines.append(f"{number:5}: {source_lines[number - 1]}")

if not matches:
    lines.append("No matching authorization symbols found.")

report.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
print(f"\nREPORT_PATH={report}")
