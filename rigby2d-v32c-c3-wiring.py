import ast
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
skip = {".venv", ".git", "__pycache__", "backups"}

def call_name(node):
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""

for path in list((root / "src").rglob("*.py")) + list((root / "tests").rglob("*.py")):
    if any(part in skip for part in path.parts):
        continue
    try:
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
    except Exception:
        continue

    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = call_name(node)
            if name in {
                "ExecutionController",
                "TaskUnderstanding",
                "DynamicPlanner",
                "ModelTierCoordinator",
                "build_model_tier_coordinator_from_env",
                "create_escalation_session",
            }:
                args = []
                for arg in node.args:
                    args.append(ast.get_source_segment(source, arg) or "?")
                kws = [
                    f"{kw.arg}={ast.get_source_segment(source, kw.value)}"
                    for kw in node.keywords
                ]
                hits.append(
                    f"{node.lineno}: {name}("
                    + ", ".join(args + kws) + ")"
                )

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in {
                "build_model_tier_coordinator_from_env",
                "create_escalation_session",
            }:
                hits.append(
                    f"{node.lineno}: DEF {node.name} "
                    f"({node.end_lineno - node.lineno + 1} lines)"
                )

    if hits:
        print("\nFILE:", path.relative_to(root))
        for hit in hits:
            print(hit)
