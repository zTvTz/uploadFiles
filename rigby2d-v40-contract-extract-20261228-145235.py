from pathlib import Path
from datetime import datetime

AGENT = Path(r"D:\AIProjects\Rigby2D-Agent")
SERVER = Path(r"D:\AIProjects\Rigby2D-MCP")
OUT = Path(r"D:/杂物/uploadFiles/rigby2d-v40-contract-extract-20261228-145235.txt")

TARGETS = [
    (AGENT / "src/rigby2d_agent/mcp_runtime.py", [
        "initialize", "protocolVersion", "serverInfo", "list_tools",
        "refresh_tools", "tools", "call_tool", "isError",
        "inputSchema", "duplicate", "cache", "clear",
    ]),
    (AGENT / "src/rigby2d_agent/tool_retriever.py", [
        "ToolSpec", "input_schema", "inputSchema", "schema",
        "name", "retrieve", "tools",
    ]),
    (AGENT / "src/rigby2d_agent/tool_validator.py", [
        "class ToolValidator", "validate", "input_schema",
        "additionalProperties", "type", "required",
    ]),
    (AGENT / "src/rigby2d_agent/tool_execution_loop.py", [
        "get_tool", "inputSchema", "annotations", "isError",
        "call_tool", "validate", "permission",
    ]),
    (SERVER / "src/mcp/protocol.js", [
        "initialize", "protocolVersion", "serverInfo", "tools/list",
        "tools/call", "isError", "inputSchema", "error",
        "JSON-RPC", "jsonrpc", "id", "method", "params",
    ]),
    (SERVER / "src/mcp/registry.js", [
        "register", "tools", "name", "inputSchema",
        "annotations", "list",
    ]),
    (SERVER / "src/mcp/server.js", [
        "initialize", "protocolVersion", "serverInfo",
        "tools/list", "tools/call", "error", "stdio",
    ]),
    (SERVER / "package.json", [
        "name", "version", "type", "scripts", "dependencies",
    ]),
    (SERVER / "test/mcp.test.js", [
        "initialize", "tools/list", "tools/call", "isError",
        "inputSchema", "protocolVersion",
    ]),
    (SERVER / "test/mcpbatch.test.js", [
        "tools/list", "tools/call", "error", "isError",
    ]),
]

def main():
    output = []
    output.append("RIGBY2D V4.0 MCP CONTRACT SOURCE EXTRACTION")
    output.append("Generated: " + datetime.now().astimezone().isoformat())
    output.append("Read-only inspection. No project source files modified.")
    output.append("")

    for path, needles in TARGETS:
        output.append("=" * 100)
        output.append("FILE: " + str(path))
        output.append("=" * 100)

        if not path.is_file():
            output.append("STATUS: MISSING")
            output.append("")
            continue

        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        hits = []
        for index, line in enumerate(lines):
            if any(term.lower() in line.lower() for term in needles):
                start = max(0, index - 12)
                end = min(len(lines), index + 19)
                hits.append((start, end))

        if not hits:
            output.append("No target keywords found.")
            output.append("")
            continue

        # Merge overlapping ranges to avoid repeating the same source.
        merged = []
        for start, end in sorted(hits):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))

        # Keep the report bounded while retaining the earliest relevant blocks.
        emitted = 0
        for start, end in merged:
            if emitted >= 260:
                output.append("[TRUNCATED: per-file extraction limit reached]")
                break
            end = min(end, start + (260 - emitted))
            output.append(f"--- lines {start + 1}-{end} ---")
            for line_no in range(start, end):
                output.append(f"{line_no + 1:5}: {lines[line_no]}")
            emitted += end - start
        output.append("")

    OUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print("REPORT=" + str(OUT))
    print("REPORT_BYTES=" + str(OUT.stat().st_size))
    print("FILES_CHECKED=" + str(len(TARGETS)))

if __name__ == "__main__":
    main()
