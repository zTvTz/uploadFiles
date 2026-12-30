import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(__file__).with_suffix(".txt")

TARGETS = {
    "execution_controller.py": ROOT / "src" / "rigby2d_agent" / "execution_controller.py",
    "test_execution_controller.py": ROOT / "tests" / "test_execution_controller.py",
    "test_task_verifier.py": ROOT / "tests" / "test_task_verifier.py",
}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def show_lines(lines, start, end):
    start = max(1, start)
    end = min(len(lines), end)
    for number in range(start, end + 1):
        print(f"{number:5}: {lines[number - 1]}")

def find_context(lines, needles, before=8, after=14):
    hits = []
    for i, line in enumerate(lines):
        if any(n in line for n in needles):
            hits.append(i)
    ranges = []
    for hit in hits:
        a = max(0, hit - before)
        b = min(len(lines), hit + after + 1)
        if ranges and a <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], b))
        else:
            ranges.append((a, b))
    for a, b in ranges:
        print(f"\n--- lines {a + 1}-{b} ---")
        show_lines(lines, a + 1, b)

def inspect_ast(path):
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    print(f"\nAST CALL-SITE SCAN: {path.name}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = None
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            if name == "verify":
                print(f"verify() call at line {node.lineno}")
                print(ast.get_source_segment(source, node))

def inspect_class_methods(path, class_name, method_names):
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines()
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in method_names:
                    print(f"\nMETHOD {class_name}.{item.name} lines {item.lineno}-{item.end_lineno}")
                    show_lines(lines, item.lineno, item.end_lineno)

with OUT.open("w", encoding="utf-8") as report:
    import sys
    old_stdout = sys.stdout
    sys.stdout = report
    try:
        print("RIGBY2D V5.0-E CONTROLLER STATUS INSPECTION")
        print("READ-ONLY: no source files are modified.")
        print(f"Project: {ROOT}")

        for label, path in TARGETS.items():
            if not path.is_file():
                raise FileNotFoundError(str(path))
            print(f"\n{'=' * 90}\nFILE: {label}\nPATH: {path}\nSHA256: {digest(path)}")

            lines = path.read_text(encoding="utf-8-sig").splitlines()

            if label == "execution_controller.py":
                inspect_class_methods(
                    path,
                    "ExecutionController",
                    {"_resume_unlocked", "run"}
                )
                print("\n--- report helpers and acceptance/status references ---")
                find_context(
                    lines,
                    [
                        "make_report",
                        "make_resume_report",
                        "acceptance_criteria",
                        "acceptance remains unverified",
                        "verification[",
                        '["status"]',
                        "status=",
                    ],
                    before=10,
                    after=18
                )
                inspect_ast(path)

            elif label == "test_execution_controller.py":
                print("\n--- verifier fakes, resume tests, acceptance and status assertions ---")
                find_context(
                    lines,
                    [
                        "class FakeVerifier",
                        "def verify(",
                        "async def verify(",
                        "acceptance_criteria",
                        "resume",
                        "needs_review",
                        "verifier_result",
                        "acceptance_is_not_claimed",
                    ],
                    before=10,
                    after=24
                )

            elif label == "test_task_verifier.py":
                print("\n--- verifier test setup and status assertions ---")
                find_context(
                    lines,
                    [
                        "def test_",
                        "acceptance_criteria",
                        '["status"]',
                        "status ==",
                        "class FakeRuntime",
                    ],
                    before=5,
                    after=12
                )

        print("\nINSPECTION COMPLETE")
    finally:
        sys.stdout = old_stdout

print(f"Report written: {OUT}")
