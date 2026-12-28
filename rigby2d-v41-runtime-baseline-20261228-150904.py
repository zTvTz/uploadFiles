from pathlib import Path
import hashlib
import re
import sys
import traceback

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(sys.argv[1])

TARGETS = [
    Path("src/rigby2d_agent/mcp_runtime.py"),
    Path("src/rigby2d_agent/tool_retriever.py"),
    Path("src/rigby2d_agent/tool_execution_loop.py"),
]

KEYWORDS = (
    "MCPRuntime", "refresh_tools", "list_tools", "get_tool",
    "call_tool", "connect", "close", "duplicate", "schema",
    "cache", "disconnect", "initialize", "subprocess",
)

def read_text(path):
    return path.read_text(encoding="utf-8-sig")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def add_file(lines, rel, full=True):
    path = PROJECT / rel
    lines.append("")
    lines.append("=" * 100)
    lines.append(f"FILE: {rel}")
    lines.append("=" * 100)

    if not path.is_file():
        lines.append("STATUS: NOT FOUND")
        return

    data = path.read_bytes()
    text = data.decode("utf-8-sig", errors="replace")
    lines.append(f"SIZE: {len(data)} bytes")
    lines.append(f"SHA256: {digest(data)}")
    lines.append(f"LINES: {len(text.splitlines())}")
    lines.append("")

    if full:
        for number, line in enumerate(text.splitlines(), 1):
            lines.append(f"{number:5}: {line}")
    else:
        selected = set()
        source = text.splitlines()
        for i, line in enumerate(source):
            if any(word.lower() in line.lower() for word in KEYWORDS):
                selected.update(range(max(0, i - 8), min(len(source), i + 16)))
        previous = -2
        for i in sorted(selected):
            if i > previous + 1:
                lines.append("       ...")
            lines.append(f"{i + 1:5}: {source[i]}")
            previous = i

def main():
    lines = [
        "RIGBY2D V4.1 MCP RUNTIME READ-ONLY BASELINE",
        f"PROJECT: {PROJECT}",
        f"PYTHON: {sys.version}",
        "SOURCE MODIFICATION: NONE",
        "",
    ]

    for rel in TARGETS:
        add_file(lines, rel, full=True)

    tests_dir = PROJECT / "tests"
    test_files = []
    if tests_dir.is_dir():
        for path in sorted(tests_dir.rglob("*.py")):
            try:
                content = read_text(path)
            except Exception:
                continue
            if any(word.lower() in content.lower() for word in KEYWORDS):
                test_files.append(path)

    lines.extend([
        "",
        "=" * 100,
        "RELEVANT TEST FILES",
        "=" * 100,
        f"COUNT: {len(test_files)}",
        "Files are included in full so test setup, fixtures and assertions remain visible.",
    ])

    for path in test_files:
        add_file(lines, path.relative_to(PROJECT), full=True)

    # Locate other definitions/usages at the boundary without dumping unrelated files.
    lines.extend([
        "",
        "=" * 100,
        "CROSS-REFERENCE INDEX",
        "=" * 100,
    ])

    source_roots = [PROJECT / "src", PROJECT / "tests"]
    patterns = re.compile(
        r"\b(MCPRuntime|refresh_tools|list_tools|get_tool|call_tool)\b"
    )
    count = 0
    for root in source_roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if path in [PROJECT / rel for rel in TARGETS] or path in test_files:
                continue
            try:
                source = read_text(path)
            except Exception:
                continue
            for number, line in enumerate(source.splitlines(), 1):
                if patterns.search(line):
                    lines.append(
                        f"{path.relative_to(PROJECT)}:{number}: {line.strip()}"
                    )
                    count += 1
                    if count >= 250:
                        lines.append("INDEX TRUNCATED AT 250 MATCHES")
                        break
            if count >= 250:
                break

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"REPORT: {OUT}")
    print(f"REPORT_BYTES: {OUT.stat().st_size}")
    print(f"RELEVANT_TEST_FILES: {len(test_files)}")
    print(f"SHA256: {digest(OUT.read_bytes())}")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
