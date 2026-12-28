from pathlib import Path
import ast
import hashlib
import re
import sys
import traceback

PROJECT = Path(sys.argv[1]).resolve()
REPORT = Path(sys.argv[2]).resolve()

EXCLUDED = {
    ".git", ".venv", "venv", "__pycache__", "backups",
    "node_modules", ".pytest_cache", ".ruff_cache",
    ".mypy_cache", "dist", "build"
}

SOURCE_ROOTS = [
    PROJECT / "src" / "rigby2d_agent",
    PROJECT / "tests",
]

NAME_TERMS = (
    "mcp", "tool", "registry", "execution",
    "controller", "runtime", "permission",
    "policy", "sandbox", "capability", "server", "client"
)

CONTENT_TERMS = (
    "mcp", "tool_registry", "tool_call",
    "tool_result", "list_tools", "call_tool",
    "permission", "authorization", "capability",
    "json_rpc", "execution_loop", "tool_execution",
    "input_schema", "output_schema", "isolation"
)

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def excluded(path):
    return any(part in EXCLUDED for part in path.parts)

def line_hits(lines, terms):
    found = []
    for i, line in enumerate(lines):
        low = line.lower()
        if any(term in low for term in terms):
            found.append(i)
    return found

def merge_spans(indices, total, before=4, after=5):
    spans = []
    for index in indices:
        start = max(0, index - before)
        end = min(total, index + after + 1)
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    return spans

def ast_symbols(source):
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [], "AST_PARSE_ERROR: " + str(exc)

    result = []

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope = []

        def visit_ClassDef(self, node):
            result.append((
                "class",
                ".".join(self.scope + [node.name]),
                node.lineno,
                getattr(node, "end_lineno", node.lineno)
            ))
            self.scope.append(node.name)
            self.generic_visit(node)
            self.scope.pop()

        def visit_FunctionDef(self, node):
            result.append((
                "function",
                ".".join(self.scope + [node.name]),
                node.lineno,
                getattr(node, "end_lineno", node.lineno)
            ))
            self.scope.append(node.name)
            self.generic_visit(node)
            self.scope.pop()

        def visit_AsyncFunctionDef(self, node):
            result.append((
                "async_function",
                ".".join(self.scope + [node.name]),
                node.lineno,
                getattr(node, "end_lineno", node.lineno)
            ))
            self.scope.append(node.name)
            self.generic_visit(node)
            self.scope.pop()

    Visitor().visit(tree)
    return result, None

def main():
    files = []
    for root in SOURCE_ROOTS:
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            if not excluded(path):
                files.append(path)

    files = sorted(set(files))
    records = []
    relevant = []

    for path in files:
        rel = path.relative_to(PROJECT).as_posix()
        try:
            raw = path.read_bytes()
            source = raw.decode("utf-8-sig")
        except Exception as exc:
            records.append((rel, None, None, "READ_ERROR: " + repr(exc)))
            continue

        digest = hashlib.sha256(raw).hexdigest()
        lines = source.splitlines()
        name_score = sum(term in path.name.lower() for term in NAME_TERMS)
        hits = line_hits(lines, CONTENT_TERMS)
        score = name_score * 3 + len(hits)

        records.append((rel, digest, len(lines), None))
        if name_score or hits:
            relevant.append((score, path, rel, source, lines, hits, digest))

    out = []
    def emit(value=""):
        out.append(str(value))

    emit("RIGBY2D-AGENT V4.0 SOURCE INVENTORY")
    emit("PROJECT: " + str(PROJECT))
    emit("SOURCE FILE COUNT: " + str(len(files)))
    emit("RELEVANT FILE COUNT: " + str(len(relevant)))
    emit("MODE: READ ONLY")
    emit()

    emit("=" * 88)
    emit("1. SOURCE FILE INVENTORY AND SHA256")
    emit("=" * 88)
    for rel, digest, count, error in records:
        if error:
            emit(f"{rel} | {error}")
        else:
            emit(f"{rel} | lines={count} | sha256={digest}")

    emit()
    emit("=" * 88)
    emit("2. RELEVANT SOURCE DETAILS")
    emit("=" * 88)

    for score, path, rel, source, lines, hits, digest in sorted(
        relevant, key=lambda item: (-item[0], item[2].lower())
    ):
        emit()
        emit("-" * 88)
        emit(f"FILE: {rel}")
        emit(f"SCORE: {score}")
        emit(f"LINES: {len(lines)}")
        emit(f"SHA256: {digest}")

        symbols, parse_error = ast_symbols(source)
        if parse_error:
            emit(parse_error)
        else:
            emit("AST SYMBOLS:")
            for kind, name, start, end in symbols:
                emit(f"  {kind} {name} [{start}-{end}]")

        if hits:
            emit("MATCHED SOURCE EXCERPTS:")
            spans = merge_spans(hits, len(lines))
            total_chars = 0
            for start, end in spans:
                excerpt = "\n".join(
                    f"{i + 1:6}: {lines[i]}"
                    for i in range(start, end)
                )
                if total_chars + len(excerpt) > 18000:
                    emit("  [EXCERPT LIMIT REACHED]")
                    break
                emit()
                emit(excerpt)
                total_chars += len(excerpt)
        else:
            emit("No content keyword matches; included by filename.")

    emit()
    emit("=" * 88)
    emit("3. ROOT-LEVEL PROJECT CONFIGURATION")
    emit("=" * 88)

    config_names = (
        "pyproject.toml", "requirements.txt",
        "requirements-dev.txt", "setup.cfg",
        "tox.ini", "pytest.ini", "mcp.json",
        "README.md"
    )
    config_terms = re.compile(
        r"mcp|modelcontextprotocol|pytest|dependencies|optional-dependencies",
        re.IGNORECASE
    )

    for name in config_names:
        path = PROJECT / name
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8-sig")
        except Exception as exc:
            emit(f"{name}: READ_ERROR {exc}")
            continue

        emit()
        emit(f"FILE: {name}")
        matches = []
        for number, line in enumerate(content.splitlines(), 1):
            if config_terms.search(line):
                matches.append((number, line))
        if matches:
            for number, line in matches[:100]:
                emit(f"{number:6}: {line}")
        else:
            emit("No MCP/dependency-related lines matched.")

    emit()
    emit("=" * 88)
    emit("4. INVENTORY LIMITATIONS")
    emit("=" * 88)
    emit("This report is a source inventory, not an implementation assessment.")
    emit("No source files were modified.")
    emit("No tests were executed.")
    emit("Review is required before defining V4.0 patch scope.")

    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("INVENTORY_RESULT=PASS")
    print("SOURCE_FILES=" + str(len(files)))
    print("RELEVANT_FILES=" + str(len(relevant)))
    print("REPORT=" + str(REPORT))
    print("REPORT_SHA256=" + sha256(REPORT))

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
