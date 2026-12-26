from pathlib import Path
import ast
import hashlib

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
TARGETS = [
    ROOT / "src/rigby2d_agent/model_escalation.py",
    ROOT / "src/rigby2d_agent/model_escalation_session.py",
    ROOT / "tests/test_model_escalation_session.py",
]

def emit_file(path):
    print("=" * 100)
    print(f"FILE={path.relative_to(ROOT)}")

    if not path.is_file():
        print("MISSING")
        return

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    print(f"SHA256={hashlib.sha256(raw).hexdigest()}")
    print(f"BYTES={len(raw)}")

    lines = source.splitlines()
    tree = ast.parse(source)
    selected = set()

    if path.name == "model_escalation.py":
        wanted = {
            "ModelUsagePolicy",
            "ModelEscalationEvent",
            "ModelEscalationRequest",
        }

        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in wanted:
                start = max(1, node.lineno - 3)
                end = min(
                    len(lines),
                    getattr(node, "end_lineno", node.lineno) + 5
                )
                selected.update(range(start, end + 1))

        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                selected.update(
                    range(
                        node.lineno,
                        getattr(node, "end_lineno", node.lineno) + 1
                    )
                )

    elif path.name == "model_escalation_session.py":
        selected.update(range(1, len(lines) + 1))

    elif path.name == "test_model_escalation_session.py":
        for node in tree.body:
            if isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                if any(token in node.name.lower() for token in (
                    "session", "escalat", "policy", "cloud", "local"
                )):
                    start = max(1, node.lineno - 2)
                    end = min(
                        len(lines),
                        getattr(node, "end_lineno", node.lineno) + 2
                    )
                    selected.update(range(start, end + 1))

    if not selected:
        print("NO_MATCHING_AST_NODES")
        return

    previous = None
    for number in sorted(selected):
        if previous is not None and number > previous + 1:
            print("...")
        print(f"{number:5}: {lines[number - 1]}")
        previous = number

for target in TARGETS:
    emit_file(target)
