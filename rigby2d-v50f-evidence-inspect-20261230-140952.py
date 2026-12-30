import ast
import hashlib
import os
import re
import sys
import traceback
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(os.environ["RIGBY_V50F_REPORT"])

TARGETS = [
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "tests/test_task_verifier.py",
    "tests/test_execution_controller.py",
    "tests/test_local_tool_calling_integration.py",
]

SEARCH_PATTERNS = [
    r"validate_project",
    r"inspect_project",
    r"describe_rig",
    r"acceptance_criteria",
    r"structuredContent",
    r"structured_content",
    r"tool_result",
    r"result\.content",
    r"result\.data",
    r"isError",
    r"inputSchema",
    r"outputSchema",
    r"animation",
    r"bone",
    r"slot",
    r"warning",
    r"evidence",
]

def write(text=""):
    with REPORT.open("a", encoding="utf-8") as f:
        f.write(str(text) + "\n")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def excerpt(path, start, end, lines):
    write("")
    write("----- " + str(path.relative_to(ROOT)) +
          " lines " + str(start) + "-" + str(end) + " -----")
    for number in range(start, min(end, len(lines)) + 1):
        write("{:5d}: {}".format(number, lines[number - 1].rstrip("\r\n")))

def ast_methods(path, wanted_classes):
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name in wanted_classes:
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found.append((node.name, child.name, child.lineno, child.end_lineno))
    for class_name, method_name, start, end in found:
        excerpt(path, start, end, lines)

def main():
    REPORT.write_text(
        "Rigby2D-Agent V5.0-F evidence contract inspection\n"
        "Project: " + str(ROOT) + "\n"
        "Mode: READ ONLY\n",
        encoding="utf-8"
    )

    write("")
    write("===== TARGET FILE HASHES =====")
    for relative in TARGETS:
        path = ROOT / relative
        if path.is_file():
            write(relative + " SHA256 " + digest(path))
        else:
            write(relative + " MISSING")

    write("")
    write("===== CORE METHOD IMPLEMENTATIONS =====")
    method_targets = {
        "task_verifier.py": {"TaskVerifier"},
        "mcp_runtime.py": {"MCPRuntime"},
        "execution_controller.py": {"ExecutionController"},
        "tool_execution_loop.py": {"ToolExecutionLoop"},
    }
    for relative, classes in method_targets.items():
        path = ROOT / "src" / "rigby2d_agent" / relative
        if path.is_file():
            write("")
            write("### " + relative + " ###")
            ast_methods(path, classes)

    write("")
    write("===== TEST FIXTURES AND TESTS =====")
    for relative in [
        "tests/test_task_verifier.py",
        "tests/test_execution_controller.py",
        "tests/test_local_tool_calling_integration.py",
    ]:
        path = ROOT / relative
        if not path.is_file():
            write("MISSING: " + relative)
            continue
        source = path.read_text(encoding="utf-8-sig")
        lines = source.splitlines(keepends=True)
        tree = ast.parse(source)

        selected = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                segment = ast.get_source_segment(source, node) or ""
                if re.search(
                    r"FakeRuntime|FakeMCP|validate_project|inspect_project|"
                    r"acceptance|structured|evidence|tool_result|isError",
                    segment,
                    re.IGNORECASE,
                ):
                    selected.append((node.lineno, node.end_lineno))

        write("")
        write("### " + relative + " ###")
        if not selected:
            write("No matching top-level test or fixture blocks.")
        for start, end in selected:
            excerpt(path, start, end, lines)

    write("")
    write("===== TOOL RESULT AND EVIDENCE FIELD USAGE =====")
    roots = [
        ROOT / "src" / "rigby2d_agent",
        ROOT / "tests",
    ]
    file_count = 0
    hit_count = 0
    compiled = [re.compile(p, re.IGNORECASE) for p in SEARCH_PATTERNS]

    for base in roots:
        for path in sorted(base.rglob("*.py")):
            if any(part in {"__pycache__", ".venv"} for part in path.parts):
                continue
            try:
                lines = path.read_text(encoding="utf-8-sig").splitlines()
            except Exception:
                continue

            hits = []
            for index, line in enumerate(lines):
                if any(pattern.search(line) for pattern in compiled):
                    hits.append(index)

            if not hits:
                continue

            file_count += 1
            write("")
            write("### " + str(path.relative_to(ROOT)) + " ###")
            emitted = set()
            for index in hits:
                lo = max(0, index - 2)
                hi = min(len(lines), index + 3)
                if any(i in emitted for i in range(lo, hi)):
                    continue
                for i in range(lo, hi):
                    emitted.add(i)
                    write("{:5d}: {}".format(i + 1, lines[i]))
                write("---")
                hit_count += 1

    write("")
    write("===== SUMMARY =====")
    write("Files with matching usage: " + str(file_count))
    write("Context blocks emitted: " + str(hit_count))
    write("Inspection completed. No project files were modified.")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        with REPORT.open("a", encoding="utf-8") as f:
            f.write("\nFATAL:\n" + traceback.format_exc() + "\n")
        print(traceback.format_exc(), file=sys.stderr)
        sys.exit(1)