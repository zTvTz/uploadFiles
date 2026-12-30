import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:/杂物/uploadFiles/rigby2d-v50b-focused-inspect-20261230-123136.txt")

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def read_source(relative):
    path = ROOT / relative
    data = path.read_bytes()
    return path, data, data.decode("utf-8-sig")

def emit_file(relative):
    path, data, source = read_source(relative)
    print("\n" + "=" * 90)
    print("FILE:", relative)
    print("SHA256:", sha256(data))
    print("LINES:", len(source.splitlines()))
    print("=" * 90)
    for number, line in enumerate(source.splitlines(), 1):
        print(f"{number:5}: {line}")

def emit_ast_methods(relative, wanted):
    path, data, source = read_source(relative)
    tree = ast.parse(source)
    lines = source.splitlines()
    found = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in wanted:
                found.append(node)

    print("\n" + "=" * 90)
    print("AST METHODS:", relative)
    print("SHA256:", sha256(data))
    print("=" * 90)

    for node in sorted(found, key=lambda item: item.lineno):
        print(f"\n--- {node.name}: lines {node.lineno}-{node.end_lineno} ---")
        for index in range(node.lineno - 1, node.end_lineno):
            print(f"{index + 1:5}: {lines[index]}")

def emit_call_context(relative, needle, radius=35):
    path, data, source = read_source(relative)
    lines = source.splitlines()
    hits = [
        index for index, line in enumerate(lines)
        if needle in line
    ]

    print("\n" + "=" * 90)
    print("CALL CONTEXT:", relative, "needle=", needle)
    print("SHA256:", sha256(data))
    print("MATCHES:", len(hits))
    print("=" * 90)

    emitted = set()
    for hit in hits:
        start = max(0, hit - radius)
        end = min(len(lines), hit + radius + 1)
        if any(index in emitted for index in range(start, end)):
            continue
        for index in range(start, end):
            emitted.add(index)
            print(f"{index + 1:5}: {lines[index]}")
        print("--- context end ---")

def main():
    report = []

    import sys
    class Capture:
        def __init__(self):
            self.parts = []
        def write(self, value):
            self.parts.append(value)
        def flush(self):
            pass

    capture = Capture()
    original = sys.stdout
    sys.stdout = capture
    try:
        emit_file("src/rigby2d_agent/task_verifier.py")
        emit_file("tests/test_task_verifier.py")

        emit_ast_methods(
            "src/rigby2d_agent/execution_controller.py",
            {"run", "_resume_unlocked", "_step_prompt"}
        )
        emit_call_context(
            "src/rigby2d_agent/execution_controller.py",
            "task_verifier.verify",
            45
        )
        emit_call_context(
            "src/rigby2d_agent/execution_controller.py",
            "acceptance_criteria",
            12
        )
        emit_call_context(
            "tests/test_execution_controller.py",
            "task_verifier",
            18
        )
    finally:
        sys.stdout = original

    text = "".join(capture.parts)
    OUT.write_text(text, encoding="utf-8")
    print("REPORT:", OUT)
    print("REPORT_SHA256:", sha256(OUT.read_bytes()))
    print("REPORT_LINES:", len(text.splitlines()))

if __name__ == "__main__":
    main()