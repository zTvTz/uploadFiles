from pathlib import Path
import ast
import hashlib
import sys

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    ("src/rigby2d_agent/task_understanding.py",
     {"TaskUnderstanding"}),
    ("src/rigby2d_agent/dynamic_planner.py",
     {"DynamicPlanner"}),
    ("src/rigby2d_agent/model_escalation.py",
     set()),
    ("src/rigby2d_agent/model_escalation_session.py",
     {"ModelEscalationSession"}),
    ("src/rigby2d_agent/llm_client.py",
     set()),
    ("tests/test_task_understanding.py", set()),
    ("tests/test_dynamic_planner.py", set()),
]
out = []

for rel, wanted_classes in targets:
    path = root / rel
    if not path.is_file():
        out += ["=" * 90, f"MISSING: {rel}", ""]
        continue

    raw = path.read_bytes()
    src = raw.decode("utf-8-sig")
    lines = src.splitlines()
    tree = ast.parse(src)

    out += [
        "=" * 90,
        rel,
        f"SHA256: {hashlib.sha256(raw).hexdigest()}",
        f"LINE_COUNT: {len(lines)}",
        "--- imports ---",
    ]

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.extend(
                f"{i:5d}: {lines[i-1]}"
                for i in range(node.lineno, node.end_lineno + 1)
            )

    if wanted_classes:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in wanted_classes:
                out.append(
                    f"\n--- class {node.name}: lines "
                    f"{node.lineno}-{node.end_lineno} ---"
                )
                out.extend(
                    f"{i:5d}: {lines[i-1]}"
                    for i in range(node.lineno, node.end_lineno + 1)
                )
    elif rel.endswith("model_escalation.py") or rel.endswith("llm_client.py"):
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                out.append(
                    f"\n--- {node.name}: lines "
                    f"{node.lineno}-{node.end_lineno} ---"
                )
                out.extend(
                    f"{i:5d}: {lines[i-1]}"
                    for i in range(node.lineno, node.end_lineno + 1)
                )
    else:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.append(
                    f"\n--- {node.name}: lines "
                    f"{node.lineno}-{node.end_lineno} ---"
                )
                out.extend(
                    f"{i:5d}: {lines[i-1]}"
                    for i in range(node.lineno, node.end_lineno + 1)
                )
    out.append("")

text = "\n".join(out) + "\n"
Path(sys.argv[1]).write_text(text, encoding="utf-8")
print(text)