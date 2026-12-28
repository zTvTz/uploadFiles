from pathlib import Path
import hashlib
import re
import sys

AGENT = Path(r"D:\AIProjects\Rigby2D-Agent")
SERVER = Path(r"D:\AIProjects\Rigby2D-MCP")
OUT = Path(sys.argv[1])

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def emit_file(path, patterns=None, context=8, max_lines=2600):
    print("\n" + "=" * 100)
    print("FILE:", path)
    if not path.is_file():
        print("MISSING")
        return

    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    print("LINES:", len(lines))
    print("SHA256:", sha256(raw))

    if not patterns:
        selected = set(range(min(len(lines), max_lines)))
    else:
        selected = set()
        for i, line in enumerate(lines):
            if any(re.search(p, line, re.I) for p in patterns):
                selected.update(range(max(0, i-context), min(len(lines), i+context+1)))

    if len(selected) > max_lines:
        selected = set(sorted(selected)[:max_lines])
        print("TRUNCATED TO", max_lines, "LINES")

    previous = -2
    for i in sorted(selected):
        if i > previous + 1:
            print("    ...")
        print(f"{i+1:5}: {lines[i]}")
        previous = i

def scan_schemas(root):
    print("\n" + "=" * 100)
    print("SCHEMA DECLARATION INVENTORY:", root)
    patterns = [
        r"inputSchema", r"additionalProperties", r"exclusiveMinimum",
        r"exclusiveMaximum", r"minItems", r"maxItems", r"minLength",
        r"maxLength", r"oneOf", r"anyOf", r"allOf", r"\bitems\s*:",
        r"\btype\s*:\s*\[", r"\benum\s*:"
    ]
    count = 0
    for path in sorted((root / "src" / "mcp").glob("*.js")):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        hits = []
        for i, line in enumerate(lines):
            if any(re.search(p, line, re.I) for p in patterns):
                hits.append(i)
        if not hits:
            continue
        count += 1
        print(f"\n--- {path.relative_to(root)} ({len(lines)} lines) ---")
        selected = set()
        for i in hits:
            selected.update(range(max(0, i-2), min(len(lines), i+3)))
        previous = -2
        for i in sorted(selected):
            if i > previous + 1:
                print("    ...")
            print(f"{i+1:5}: {lines[i]}")
            previous = i
    print("\nSCHEMA_FILES_WITH_MATCHES:", count)

def scan_write_calls(root):
    print("\n" + "=" * 100)
    print("ALL POTENTIAL FILE WRITE SITES:", root)
    patterns = [
        r"writeFile", r"writeFileSync", r"createWriteStream",
        r"copyFile", r"rename", r"mkdir", r"mkdtemp",
        r"open\s*\(", r"output_folder", r"outputFolder",
        r"writable\s*\(", r"realpath", r"symlink",
        r"defoldModel", r"exportSpriteSheet", r"convert_project",
        r"saveProject", r"saveFile"
    ]
    for path in sorted((root / "src" / "mcp").glob("*.js")):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        hits = [i for i, line in enumerate(lines)
                if any(re.search(p, line, re.I) for p in patterns)]
        if not hits:
            continue
        print(f"\n--- {path.relative_to(root)} ({len(lines)} lines) ---")
        selected = set()
        for i in hits:
            selected.update(range(max(0, i-5), min(len(lines), i+7)))
        previous = -2
        for i in sorted(selected):
            if i > previous + 1:
                print("    ...")
            print(f"{i+1:5}: {lines[i]}")
            previous = i

def main():
    with OUT.open("w", encoding="utf-8", newline="\n") as original:
        import contextlib
        with contextlib.redirect_stdout(original):
            print("RIGBY2D V4.2 FINAL SOURCE INSPECTION")
            print("READ ONLY - NO SOURCE MODIFICATIONS")
            print("Agent:", AGENT)
            print("Server:", SERVER)

            # Server protocol: full implementation and initialization.
            emit_file(
                SERVER / "src/mcp/protocol.js",
                patterns=[
                    r"checkArguments", r"createServer", r"createProtocol",
                    r"PROTOCOL_VERSIONS", r"initialize", r"tools/list",
                    r"tools/call", r"inputSchema", r"new Map",
                    r"callTool", r"structuredContent", r"isError"
                ],
                context=18,
                max_lines=1800
            )

            # Server registration and all write-capable implementations.
            for name in [
                "src/mcp/server.js",
                "src/mcp/registry.js",
                "src/mcp/tools.js",
                "src/mcp/edits.js",
                "src/mcp/authoring.js"
            ]:
                emit_file(
                    SERVER / name,
                    patterns=[
                        r"createServer", r"createTools", r"createEditTools",
                        r"new Map", r"Workspace", r"writable",
                        r"existing", r"writeFile", r"copyFile",
                        r"rename", r"mkdir", r"output",
                        r"exportSpriteSheet", r"defoldModel",
                        r"batch_edit", r"save", r"realpath",
                        r"symlink"
                    ],
                    context=10,
                    max_lines=2200
                )

            scan_schemas(SERVER)
            scan_write_calls(SERVER)

            # Agent local authorization source and its defaults.
            emit_file(
                AGENT / "src/rigby2d_agent/tool_execution_loop.py",
                patterns=[
                    r"allow_project_edits", r"allow_destructive_actions",
                    r"_permission_allowed", r"readOnlyHint",
                    r"destructiveHint", r"annotations",
                    r"ToolExecutionLoop"
                ],
                context=18,
                max_lines=1000
            )

            # Agent runtime configuration and schema validation.
            for name in [
                "src/rigby2d_agent/tool_validator.py",
                "src/rigby2d_agent/mcp_runtime.py",
                "src/rigby2d_agent/execution_controller.py"
            ]:
                emit_file(
                    AGENT / name,
                    patterns=[
                        r"Draft202012Validator", r"check_schema",
                        r"validate_call", r"allow_project_edits",
                        r"allow_destructive_actions", r"ToolExecutionLoop",
                        r"MCPRuntime", r"refresh_tools",
                        r"inputSchema", r"annotations"
                    ],
                    context=12,
                    max_lines=1200
                )

            # Existing tests relevant to the security boundary.
            for name in [
                "tests/test_mcp_annotations.py",
                "tests/test_tool_validator.py",
                "tests/test_tool_execution_loop.py",
                "tests/test_v41_runtime_contract.py"
            ]:
                emit_file(AGENT / name, patterns=None, max_lines=1800)

            for name in [
                "test/mcp.test.js",
                "test/mcpconstraints.test.js",
                "test/mcpbatch.test.js"
            ]:
                emit_file(SERVER / name, patterns=None, max_lines=1800)

            print("\nINSPECTION_COMPLETE")

    print("REPORT_WRITTEN:", OUT)
    print("REPORT_SHA256:", sha256(OUT.read_bytes()))

if __name__ == "__main__":
    main()
