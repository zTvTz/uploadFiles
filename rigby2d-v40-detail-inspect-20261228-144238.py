from pathlib import Path
import ast
import hashlib
import re
import sys
import json
import traceback

PROJECT = Path(sys.argv[1]).resolve()
SERVER = Path(sys.argv[2]).resolve()
REPORT = Path(sys.argv[3]).resolve()

AGENT_FILES = [
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/tool_retriever.py",
    "src/rigby2d_agent/tool_validator.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "tests/test_mcp_annotations.py",
    "tests/test_tool_execution_loop.py",
    "tests/test_tool_retrieval.py",
    "tests/test_tool_validator.py",
    "tests/test_local_tool_calling_integration.py",
    "tests/test_tool_execution_escalation.py",
]

CONTROLLER_METHODS = {
    "__init__",
    "_retrieval_query",
    "_make_loop",
    "run",
}

SERVER_EXTENSIONS = {".js", ".mjs", ".cjs", ".json"}
SERVER_EXCLUDES = {
    ".git", "node_modules", "dist", "build",
    ".cache", "coverage"
}
SERVER_TERMS = re.compile(
    r"registerTool|setRequestHandler|ListToolsRequestSchema|"
    r"CallToolRequestSchema|inputSchema|outputSchema|"
    r"readOnlyHint|destructiveHint|tools/list|tools/call|"
    r"workspace|allowed.?root|permission|annotations",
    re.IGNORECASE
)

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

out = []

def emit(value=""):
    out.append(str(value))

def emit_file(path, label=None):
    if not path.is_file():
        emit(f"MISSING: {path}")
        return
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig", errors="replace")
    lines = source.splitlines()
    emit()
    emit("=" * 100)
    emit("FILE: " + (label or str(path)))
    emit("LINES: " + str(len(lines)))
    emit("BYTES: " + str(len(raw)))
    emit("SHA256: " + digest(path))
    emit("=" * 100)
    for number, line in enumerate(lines, 1):
        emit(f"{number:6}: {line}")

def controller_extract(path):
    if not path.is_file():
        emit("Controller file missing.")
        return
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    cls = next(
        (n for n in tree.body
         if isinstance(n, ast.ClassDef) and n.name == "ExecutionController"),
        None
    )
    if cls is None:
        emit("ExecutionController class not found.")
        return

    raw = path.read_bytes()
    emit()
    emit("=" * 100)
    emit("CONTROLLER TOOL-INTEGRATION METHODS")
    emit("FILE: " + str(path))
    emit("SHA256: " + hashlib.sha256(raw).hexdigest())
    emit("=" * 100)

    for node in cls.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name not in CONTROLLER_METHODS:
            continue
        start = node.lineno
        end = getattr(node, "end_lineno", start)
        lines = source.splitlines()
        emit()
        emit(f"METHOD: {node.name} [{start}-{end}]")
        for i in range(start - 1, end):
            emit(f"{i + 1:6}: {lines[i]}")

def inspect_server():
    emit()
    emit("=" * 100)
    emit("EXTERNAL MCP SERVER PROJECT")
    emit("PATH: " + str(SERVER))
    emit("=" * 100)

    if not SERVER.is_dir():
        emit("SERVER_PROJECT_NOT_FOUND")
        return

    files = []
    for path in SERVER.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SERVER_EXCLUDES for part in path.parts):
            continue
        if path.suffix.lower() in SERVER_EXTENSIONS:
            files.append(path)

    files.sort()
    emit("SERVER_SOURCE_FILE_COUNT: " + str(len(files)))

    for path in files:
        rel = path.relative_to(SERVER).as_posix()
        emit(f"FILE: {rel} | bytes={path.stat().st_size} | sha256={digest(path)}")

    emit()
    emit("SERVER PROTOCOL-RELATED SOURCE EXCERPTS")

    total = 0
    for path in files:
        if path.name.lower() == "package-lock.json":
            continue
        try:
            source = path.read_text(encoding="utf-8-sig", errors="replace")
        except Exception as exc:
            emit(f"READ_ERROR {path}: {exc}")
            continue

        lines = source.splitlines()
        hits = [
            i for i, line in enumerate(lines)
            if SERVER_TERMS.search(line)
        ]
        if not hits:
            continue

        emit()
        emit(f"SERVER_FILE: {path.relative_to(SERVER).as_posix()}")
        emit(f"SHA256: {digest(path)}")

        spans = []
        for i in hits:
            start = max(0, i - 5)
            end = min(len(lines), i + 8)
            if spans and start <= spans[-1][1]:
                spans[-1] = (spans[-1][0], max(spans[-1][1], end))
            else:
                spans.append((start, end))

        for start, end in spans:
            excerpt = "\n".join(
                f"{i + 1:6}: {lines[i]}"
                for i in range(start, end)
            )
            if total + len(excerpt) > 90000:
                emit("[SERVER EXCERPT LIMIT REACHED]")
                return
            emit(excerpt)
            emit()
            total += len(excerpt)

def main():
    emit("RIGBY2D V4.0 DETAILED SOURCE INSPECTION")
    emit("AGENT_PROJECT: " + str(PROJECT))
    emit("SERVER_PROJECT: " + str(SERVER))
    emit("MODE: READ ONLY")
    emit()

    for rel in AGENT_FILES:
        emit_file(PROJECT / rel, rel)

    controller_extract(
        PROJECT / "src/rigby2d_agent/execution_controller.py"
    )

    inspect_server()

    emit()
    emit("=" * 100)
    emit("END OF REPORT")
    emit("No source files were modified.")
    emit("=" * 100)

    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("INSPECTION_RESULT=PASS")
    print("REPORT=" + str(REPORT))
    print("REPORT_SHA256=" + digest(REPORT))
    print("REPORT_BYTES=" + str(REPORT.stat().st_size))

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
