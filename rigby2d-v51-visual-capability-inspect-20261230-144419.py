from pathlib import Path
import ast
import hashlib
import re
import sys
import traceback

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(__import__("os").environ["RIGBY_V51_REPORT"])

TARGETS = [
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/task_state.py",
    "src/rigby2d_agent/task_understanding.py",
]

KEYWORDS = re.compile(
    r"screenshot|screen_capture|capture|image|visual|preview|"
    r"render|viewport|evidence|artifact|attachment|"
    r"save.*(file|image)|write.*(file|image)",
    re.IGNORECASE,
)

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def emit(lines, text=""):
    lines.append(str(text))

def inspect_file(rel, lines):
    path = PROJECT / rel
    emit(lines, "")
    emit(lines, "=" * 88)
    emit(lines, "FILE: " + rel)

    if not path.is_file():
        emit(lines, "STATUS: NOT FOUND")
        return

    source = path.read_text(encoding="utf-8-sig")
    emit(lines, "SHA256: " + sha256(path))
    emit(lines, "LINES: " + str(len(source.splitlines())))

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        emit(lines, "AST ERROR: " + str(exc))
        tree = None

    if tree is not None:
        emit(lines, "-- Classes and methods --")
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                emit(lines, "{}:{} {}".format(
                    type(node).__name__,
                    node.lineno,
                    node.name
                ))

    emit(lines, "-- Relevant source lines (context ±2) --")
    source_lines = source.splitlines()
    hits = [
        i for i, line in enumerate(source_lines)
        if KEYWORDS.search(line)
    ]
    if not hits:
        emit(lines, "NO KEYWORD MATCHES")
    else:
        selected = set()
        for i in hits:
            selected.update(range(max(0, i - 2), min(len(source_lines), i + 3)))

        previous = -2
        for i in sorted(selected):
            if i > previous + 1:
                emit(lines, "...")
            emit(lines, "{:5d}: {}".format(i + 1, source_lines[i]))
            previous = i

def main():
    lines = []
    emit(lines, "Rigby2D-Agent V5.1 visual capability inspection")
    emit(lines, "PROJECT: " + str(PROJECT))
    emit(lines, "MODE: READ ONLY")
    emit(lines, "NO SOURCE FILES WILL BE MODIFIED")
    emit(lines, "PYTHON: " + sys.version.replace("\n", " "))

    for rel in TARGETS:
        inspect_file(rel, lines)

    emit(lines, "")
    emit(lines, "=" * 88)
    emit(lines, "Additional source-wide keyword inventory")

    src = PROJECT / "src" / "rigby2d_agent"
    if src.is_dir():
        for path in sorted(src.rglob("*.py")):
            try:
                text = path.read_text(encoding="utf-8-sig")
            except Exception as exc:
                emit(lines, "READ ERROR {}: {}".format(path, exc))
                continue

            matches = [
                (i, line.strip())
                for i, line in enumerate(text.splitlines(), 1)
                if KEYWORDS.search(line)
            ]
            if matches:
                emit(lines, "")
                emit(lines, str(path.relative_to(PROJECT)))
                for number, line in matches[:80]:
                    emit(lines, "  {:5d}: {}".format(number, line[:240]))
                if len(matches) > 80:
                    emit(lines, "  ... {} additional matches".format(len(matches) - 80))

    emit(lines, "")
    emit(lines, "INSPECTION COMPLETE")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
