import ast
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
SRC = PROJECT / "src" / "rigby2d_agent"
TESTS = PROJECT / "tests"

TARGET_NAMES = {
    "ToolSpec",
    "ToolCall",
    "ModelTierEvent",
    "JsonlModelAuditSink",
}

RELATED_TERMS = (
    "tool",
    "modeltier",
    "model_audit",
    "audit_sink",
    "llmrequest",
    "llmresponse",
)

def relevant_name(name):
    lower = name.lower()
    return (
        name in TARGET_NAMES
        or any(term in lower for term in RELATED_TERMS)
    )

def emit(text=""):
    print(text)

def inspect_file(path, test_mode=False):
    try:
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=str(path))
    except Exception as exc:
        emit(f"\n[READ/PARSE ERROR] {path}: {type(exc).__name__}: {exc}")
        return

    selected = []

    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if test_mode:
                name = node.name.lower()
                if any(term in name for term in (
                    "tool", "modeltier", "audit", "escalat"
                )):
                    selected.append(node)
            elif relevant_name(node.name):
                selected.append(node)

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            names = []
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        names.append(target.id)
            elif isinstance(node.target, ast.Name):
                names.append(node.target.id)

            if any(relevant_name(name) for name in names):
                selected.append(node)

    if not selected:
        return

    emit("\n" + "=" * 100)
    emit(f"FILE: {path.relative_to(PROJECT)}")
    emit(f"MODE: {'TESTS' if test_mode else 'SOURCE'}")
    emit("=" * 100)

    imports = [
        node for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]

    emit("\n--- MODULE IMPORTS ---")
    for node in imports:
        emit(ast.get_source_segment(source, node) or "")

    for node in selected:
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", start)
        emit(f"\n--- {type(node).__name__}: {getattr(node, 'name', '<assignment>')} "
             f"(lines {start}-{end}) ---")
        emit(ast.get_source_segment(source, node) or "")

def main():
    emit("RIGBY2D V3.2-A PROTOCOL PRIMITIVES INSPECTION")
    emit(f"Project: {PROJECT}")
    emit(f"Source: {SRC}")
    emit(f"Tests: {TESTS}")

    if not SRC.is_dir():
        raise SystemExit(f"Source directory missing: {SRC}")

    source_files = sorted(SRC.rglob("*.py"))
    test_files = sorted(TESTS.rglob("*.py")) if TESTS.is_dir() else []

    emit(f"\nSource Python files scanned: {len(source_files)}")
    emit(f"Test Python files scanned: {len(test_files)}")

    for path in source_files:
        inspect_file(path, test_mode=False)

    for path in test_files:
        inspect_file(path, test_mode=True)

    emit("\nINSPECTION COMPLETE")

if __name__ == "__main__":
    main()
