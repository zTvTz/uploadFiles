import ast
import hashlib
import os
import sys
import traceback
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])

TARGETS = [
    PROJECT / "src" / "rigby2d_agent" / "task_verifier.py",
    PROJECT / "src" / "rigby2d_agent" / "execution_controller.py",
    PROJECT / "src" / "rigby2d_agent" / "task_understanding.py",
    PROJECT / "tests" / "test_task_verifier.py",
    PROJECT / "tests" / "test_execution_controller.py",
]

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def source_segment(lines, start, end):
    return "".join(
        f"{i}: {lines[i-1]}"
        for i in range(start, min(end, len(lines)) + 1)
    )

def get_node_source(lines, node):
    return source_segment(lines, node.lineno, node.end_lineno)

def report_file(path):
    print("\n" + "=" * 100)
    print("FILE:", path)
    print("=" * 100)

    if not path.is_file():
        print("MISSING")
        return

    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    lines = text.splitlines(keepends=True)

    print("SHA256:", sha256(path))
    print("LINE_COUNT:", len(lines))

    tree = ast.parse(text, filename=str(path))

    if path.name == "task_verifier.py":
        cls = next(
            (n for n in tree.body
             if isinstance(n, ast.ClassDef) and n.name == "TaskVerifier"),
            None
        )
        if cls is None:
            print("TaskVerifier class not found")
            return

        print("\n--- TaskVerifier class methods ---")
        for node in cls.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [a.arg for a in node.args.args]
                print(
                    f"{node.name}: lines {node.lineno}-{node.end_lineno}; "
                    f"args={args}"
                )

        print("\n--- verify() complete implementation ---")
        verify = next(
            (n for n in cls.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name == "verify"),
            None
        )
        if verify:
            print(get_node_source(lines, verify))
        else:
            print("verify() not found")

        print("\n--- Result construction and status-related code ---")
        for node in cls.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                segment = get_node_source(lines, node)
                if any(term in segment.lower() for term in (
                    "status", "evidence", "passed", "failed",
                    "warning", "result", "acceptance"
                )):
                    print(f"\n### {node.name} ({node.lineno}-{node.end_lineno})")
                    print(segment)

    elif path.name == "execution_controller.py":
        print("\n--- TaskVerifier call sites and acceptance criteria context ---")
        for node in ast.walk(tree):
            if isinstance(node, (ast.Call,)):
                func = node.func
                name = getattr(func, "attr", None) or getattr(func, "id", None)
                if name == "verify":
                    start = max(1, node.lineno - 12)
                    end = min(len(lines), node.end_lineno + 12)
                    print(f"\n### verify call, line {node.lineno}")
                    print(source_segment(lines, start, end))

        print("\n--- TaskDefinition reconstruction / persistence references ---")
        for node in ast.walk(tree):
            if isinstance(node, (ast.Call, ast.Attribute, ast.Name)):
                segment = ast.get_source_segment(text, node) or ""
                if any(term in segment for term in (
                    "TaskDefinition.from_dict",
                    "acceptance_criteria",
                    "task_definition"
                )):
                    if len(segment) < 1000:
                        print(f"line {getattr(node, 'lineno', '?')}: {segment}")

    elif path.name == "task_understanding.py":
        print("\n--- TaskDefinition class ---")
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "TaskDefinition":
                print(get_node_source(lines, node))

        print("\n--- acceptance_criteria references ---")
        for i, line in enumerate(lines, 1):
            if "acceptance_criteria" in line:
                print(f"\n### line {i}")
                print(source_segment(lines, max(1, i-5), min(len(lines), i+8)))

    else:
        print("\n--- Test functions mentioning verifier / acceptance / evidence ---")
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                segment = get_node_source(lines, node)
                if any(term in segment.lower() for term in (
                    "acceptance_criteria", "evidence", "task_verifier",
                    "needs_review", "verification", "verify("
                )):
                    print(f"\n### {node.name} ({node.lineno}-{node.end_lineno})")
                    print(segment)

def main():
    print("V5.0-D READ-ONLY VERIFIER AND EVIDENCE INSPECTION")
    print("PROJECT:", PROJECT)
    print("PYTHON:", sys.version)
    print("NO SOURCE MODIFICATIONS")

    for path in TARGETS:
        report_file(path)

    print("\n" + "=" * 100)
    print("INSPECTION COMPLETE")

try:
    with REPORT.open("w", encoding="utf-8", newline="\n") as f:
        original_stdout = sys.stdout
        sys.stdout = f
        try:
            main()
        finally:
            sys.stdout = original_stdout
    print("REPORT_CREATED:", REPORT)
    print("REPORT_BYTES:", REPORT.stat().st_size)
except Exception:
    traceback.print_exc()
    raise
