import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
TARGETS = [
    "tests/test_model_tier_coordinator.py",
    "tests/test_model_escalation.py",
]

KEYWORDS = (
    "local", "cloud", "policy", "endpoint", "fallback",
    "concurr", "callback", "request", "error", "disabled",
)

def digest(data):
    return hashlib.sha256(data).hexdigest()

for relative in TARGETS:
    path = ROOT / relative
    print("=" * 100)
    print(f"FILE: {relative}")

    if not path.is_file():
        print("MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source, filename=relative)

    print(f"SIZE: {len(raw)}")
    print(f"SHA256: {digest(raw)}")
    print(f"LINE_COUNT: {len(lines)}")
    print()
    print("--- IMPORTS ---")

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            print("\n".join(lines[node.lineno - 1:node.end_lineno]))

    print()
    print("--- TEST INVENTORY ---")

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                print(f"{node.lineno}-{node.end_lineno}: {node.name}")

        elif isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if child.name.startswith("test_"):
                        print(
                            f"{child.lineno}-{child.end_lineno}: "
                            f"{node.name}.{child.name}"
                        )

    print()
    print("--- COMPLETE TEST SOURCE ---")
    print(source)
    print()

