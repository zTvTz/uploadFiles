from pathlib import Path
import hashlib
import re
import sys
import traceback

SERVER = Path(sys.argv[1]).resolve()
REPORT = Path(sys.argv[2]).resolve()

FILES = [
    "package.json",
    "src/mcp/server.js",
    "src/mcp/tools.js",
    "src/mcp/protocol.js",
    "src/mcp/registry.js",
    "src/mcp/edits.js",
    "src/mcp/authoring.js",
    "test/mcp.test.js",
    "test/mcpauthoring.test.js",
    "test/mcpbatch.test.js",
    "test/mcpconstraints.test.js",
    "test/mcpcontrols.test.js",
    "test/mcpfilm.test.js",
    "test/mcprig.test.js",
    "test/mcpscene.test.js",
]

TERMS = re.compile(
    r"registerTool|annotations|readOnlyHint|destructiveHint|"
    r"idempotentHint|openWorldHint|inputSchema|outputSchema|"
    r"CallToolRequestSchema|ListToolsRequestSchema|"
    r"setRequestHandler|workspace|allowedRoot|"
    r"realpath|resolve\(|writeFile|unlink|rename|"
    r"mkdir|delete|remove|permission|confirmation",
    re.IGNORECASE,
)

out = []

def emit(value=""):
    out.append(str(value))

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def emit_file(rel):
    path = SERVER / rel
    emit()
    emit("=" * 100)
    emit("FILE: " + rel)
    if not path.is_file():
        emit("MISSING")
        return

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig", errors="replace")
    lines = source.splitlines()
    emit("LINES: " + str(len(lines)))
    emit("BYTES: " + str(len(raw)))
    emit("SHA256: " + digest(path))
    emit("=" * 100)

    for i, line in enumerate(lines, 1):
        emit(f"{i:6}: {line}")

def emit_mcp_index():
    emit()
    emit("=" * 100)
    emit("MCP MODULE SECURITY AND CAPABILITY INDEX")
    emit("=" * 100)

    root = SERVER / "src/mcp"
    if not root.is_dir():
        emit("MISSING src/mcp")
        return

    for path in sorted(root.glob("*.js")):
        source = path.read_text(encoding="utf-8-sig", errors="replace")
        lines = source.splitlines()
        hits = [
            i for i, line in enumerate(lines)
            if TERMS.search(line)
        ]
        if not hits:
            continue

        emit()
        emit("FILE: " + path.relative_to(SERVER).as_posix())
        emit("SHA256: " + digest(path))

        spans = []
        for i in hits:
            start = max(0, i - 4)
            end = min(len(lines), i + 7)
            if spans and start <= spans[-1][1]:
                spans[-1] = (spans[-1][0], max(spans[-1][1], end))
            else:
                spans.append((start, end))

        for start, end in spans:
            for i in range(start, end):
                emit(f"{i + 1:6}: {lines[i]}")
            emit()

def main():
    emit("RIGBY2D V4.0 MCP SERVER PROTOCOL INSPECTION")
    emit("SERVER: " + str(SERVER))
    emit("MODE: READ ONLY")
    emit("NO SOURCE MODIFICATIONS")
    emit()

    for rel in FILES:
        emit_file(rel)

    emit_mcp_index()

    emit()
    emit("=" * 100)
    emit("END OF REPORT")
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