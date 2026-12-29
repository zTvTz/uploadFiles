import ast
import hashlib
import sys
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
TESTS = PROJECT / "tests"
REPORT = Path(sys.argv[1])

TARGETS = [
    "test_execution_controller.py",
    "test_local_tool_calling_integration.py",
    "test_model_escalation_integration.py",
    "test_model_tier_integration.py",
    "test_tool_execution_escalation.py",
    "test_tool_execution_loop.py",
    "test_task_verifier.py",
]

lines = []

def emit(value=""):
    lines.append(str(value))

def source_segment(source, node):
    return "\n".join(
        "{:5d}: {}".format(i, source[i - 1])
        for i in range(node.lineno, node.end_lineno + 1)
    )

def names_in(node):
    result = set()
    for item in ast.walk(node):
        if isinstance(item, ast.Name):
            result.add(item.id)
    return result

emit("RIGBY2D V4.3-A FAKE MCP CONTEXT")
emit("PROJECT=" + str(PROJECT))
emit("")

for filename in TARGETS:
    path = TESTS / filename
    emit("=" * 88)
    emit("FILE=" + str(path.relative_to(PROJECT)))

    if not path.is_file():
        emit("FILE_MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    source_lines = source.splitlines()

    emit("SHA256=" + hashlib.sha256(raw).hexdigest())

    try:
        tree = ast.parse(source, filename=str(path))
    except Exception as exc:
        emit("PARSE_ERROR=" + repr(exc))
        continue

    selected = []

    # Test-double classes and all their methods.
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            methods = {
                m.name: m for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            if "get_tool" in methods:
                selected.append(("GET_TOOL_CLASS " + node.name, node))

    # Schema/retrieval helper functions and constants.
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lower = node.name.lower()
            if any(x in lower for x in ("retriev", "schema", "tool")):
                selected.append(("TOP_LEVEL_HELPER " + node.name, node))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            text = ast.get_source_segment(source, node) or ""
            lower = text.lower()
            if "schema" in lower or "retrieval" in lower:
                selected.append(("SCHEMA_OR_RETRIEVAL_ASSIGNMENT", node))

    # Failed test functions previously identified.
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                selected.append(("TEST_FUNCTION " + node.name, node))

    # Deduplicate AST nodes.
    seen = set()
    for label, node in selected:
        key = (node.lineno, node.end_lineno)
        if key in seen:
            continue
        seen.add(key)

        emit("")
        emit("--- " + label + " lines {}-{} ---".format(
            node.lineno, node.end_lineno
        ))
        emit(source_segment(source_lines, node))

    # Find direct monkeypatches/assignments involving runtime call_tool/get_tool.
    emit("")
    emit("--- CALL_TOOL / GET_TOOL REFERENCES ---")
    found = 0
    for number, line in enumerate(source_lines, 1):
        lower = line.lower()
        if (
            "call_tool" in lower
            or "get_tool" in lower
            or "inputschema" in lower
        ):
            emit("{:5d}: {}".format(number, line))
            found += 1
    emit("REFERENCE_LINE_COUNT=" + str(found))
    emit("")

REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("REPORT=" + str(REPORT))
print("REPORT_LINES=" + str(len(lines)))
print("RESULT=SUCCESS")
