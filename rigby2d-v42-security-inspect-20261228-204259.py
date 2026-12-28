from pathlib import Path
import hashlib
import re

AGENT = Path(r"D:\AIProjects\Rigby2D-Agent")
SERVER = Path(r"D:\AIProjects\Rigby2D-MCP")
REPORT = Path(__file__).with_suffix(".txt")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def emit_file(path, ranges=None, patterns=None):
    print("\n" + "=" * 100)
    print("FILE:", path)
    if not path.is_file():
        print("MISSING")
        return
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    print("LINES:", len(lines))
    print("SHA256:", digest(path))

    selected = set()
    if ranges:
        for start, end in ranges:
            selected.update(range(max(1, start), min(len(lines), end) + 1))
    if patterns:
        for i, line in enumerate(lines, 1):
            if any(re.search(p, line, re.I) for p in patterns):
                selected.update(range(max(1, i - 8), min(len(lines), i + 24) + 1))

    if not selected:
        selected = set(range(1, len(lines) + 1))

    previous = 0
    for n in sorted(selected):
        if n > previous + 1:
            print("    ...")
        print(f"{n:5}: {lines[n-1]}")
        previous = n

def main():
    print("RIGBY2D V4.2 SECURITY AND VALIDATION SOURCE INSPECTION")
    print("MODE: READ ONLY")
    print("AGENT:", AGENT)
    print("SERVER:", SERVER)

    # Server protocol: schema validation, tool discovery and invocation.
    emit_file(
        SERVER / "src/mcp/protocol.js",
        patterns=[
            r"function checkArguments",
            r"checkArguments",
            r"function createServer",
            r"tools/list",
            r"tools/call",
            r"inputSchema",
            r"structuredContent",
            r"isError",
            r"protocolVersion",
            r"listChanged",
        ],
    )

    # Workspace confinement and every write-related handler.
    emit_file(
        SERVER / "src/mcp/tools.js",
        ranges=[
            (29, 83),
            (420, 470),
            (480, 545),
            (560, 620),
        ],
        patterns=[
            r"ws\.writable",
            r"ws\.existing",
            r"fs\.writeFile",
            r"fs\.mkdir",
            r"async function convert",
            r"async function defoldModel",
            r"async function exportSpriteSheet",
        ],
    )

    # Server protocol and file-boundary tests.
    for name in [
        "test/mcp.test.js",
        "test/mcpconstraints.test.js",
        "test/mcpbatch.test.js",
    ]:
        emit_file(SERVER / name)

    # Agent authorization and complete JSON Schema validation.
    emit_file(
        AGENT / "src/rigby2d_agent/tool_execution_loop.py",
        patterns=[
            r"def _permission_allowed",
            r"readOnlyHint",
            r"destructiveHint",
            r"allow_project_edits",
            r"allow_destructive_actions",
            r"get_tool",
            r"validate_call",
            r"call_tool",
        ],
    )

    emit_file(AGENT / "src/rigby2d_agent/tool_validator.py")
    emit_file(AGENT / "src/rigby2d_agent/mcp_runtime.py")

    # Existing permission and schema tests.
    for name in [
        "tests/test_mcp_annotations.py",
        "tests/test_tool_validator.py",
        "tests/test_tool_execution_loop.py",
        "tests/test_v41_runtime_contract.py",
    ]:
        emit_file(AGENT / name)

    print("\nINSPECTION_COMPLETE=YES")
    print("SOURCE_MODIFIED=NO")

if __name__ == "__main__":
    import contextlib
    with REPORT.open("w", encoding="utf-8", newline="\n") as f:
        with contextlib.redirect_stdout(f):
            main()
    print("REPORT:", REPORT)
    print("REPORT_SHA256:", digest(REPORT))