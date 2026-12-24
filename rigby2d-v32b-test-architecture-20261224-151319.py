import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
TARGETS = [
    "src/rigby2d_agent/model_tier_coordinator.py",
    "src/rigby2d_agent/model_escalation.py",
    "tests/test_model_tier_coordinator.py",
    "tests/test_model_escalation.py",
]

KEYWORDS = (
    "session", "cloud", "local", "policy", "endpoint",
    "escalat", "audit", "callback", "concurr", "fallback",
)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def selected_test_nodes(tree):
    selected = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_") and any(
                word in node.name.lower() for word in KEYWORDS
            ):
                selected.append(node)
        elif isinstance(node, ast.ClassDef):
            methods = []
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if child.name.startswith("test_") and any(
                        word in child.name.lower() for word in KEYWORDS
                    ):
                        methods.append(child)
            if methods:
                selected.append((node, methods))
    return selected

lines = []
lines.append("V3.2-B TEST ARCHITECTURE READ-ONLY INSPECTION")
lines.append(f"PROJECT: {ROOT}")
lines.append("")

for relative in TARGETS:
    path = ROOT / relative
    lines.append("=" * 100)
    lines.append(f"FILE: {relative}")

    if not path.is_file():
        lines.append("MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines.append(f"SIZE: {len(raw)}")
    lines.append(f"SHA256: {digest(raw)}")
    lines.append("")

    tree = ast.parse(source, filename=relative)
    source_lines = source.splitlines()

    lines.append("--- IMPORTS ---")
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            lines.extend(source_lines[node.lineno - 1:node.end_lineno])

    if relative.endswith("model_tier_coordinator.py"):
        lines.append("")
        lines.append("--- ENUMS / EXCEPTIONS / EVENT TYPES ---")
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                if node.name != "ModelTierCoordinator":
                    lines.extend(source_lines[node.lineno - 1:node.end_lineno])
                    lines.append("")

        lines.append("--- MODEL TIER COORDINATOR FULL CLASS ---")
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "ModelTierCoordinator":
                lines.extend(source_lines[node.lineno - 1:node.end_lineno])

    elif relative.endswith("model_escalation.py"):
        lines.append("")
        lines.append("--- FULL SOURCE ---")
        lines.extend(source_lines)

    else:
        lines.append("")
        lines.append("--- TEST CLASS / FUNCTION INVENTORY ---")
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                names = [
                    child.name for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and child.name.startswith("test_")
                ]
                lines.append(f"CLASS {node.name}: {names}")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("test_"):
                    lines.append(f"FUNCTION {node.name}")

        lines.append("")
        lines.append("--- RELEVANT TEST IMPLEMENTATIONS ---")
        for item in selected_test_nodes(tree):
            if isinstance(item, tuple):
                cls, methods = item
                lines.append(f"\n### CLASS {cls.name}")
                lines.extend(source_lines[cls.lineno - 1:cls.end_lineno])
            else:
                lines.append(f"\n### FUNCTION {item.name}")
                lines.extend(source_lines[item.lineno - 1:item.end_lineno])

    lines.append("")

report = "\n".join(lines) + "\n"
print(report)
