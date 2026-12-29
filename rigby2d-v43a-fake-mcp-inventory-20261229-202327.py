import ast
import hashlib
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
TESTS = PROJECT / "tests"
REPORT = Path(__import__("sys").argv[1])

lines = []

def emit(value=""):
    lines.append(str(value))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def has_key(node, key):
    if not isinstance(node, ast.Dict):
        return False
    return any(
        isinstance(k, ast.Constant) and k.value == key
        for k in node.keys
    )

def method_report(method):
    returns = [
        n for n in ast.walk(method)
        if isinstance(n, ast.Return)
    ]
    schema_mentions = []
    for n in ast.walk(method):
        if isinstance(n, ast.Constant) and n.value == "inputSchema":
            schema_mentions.append(n.lineno)
    dict_return_lines = [
        n.lineno for n in returns if isinstance(n.value, ast.Dict)
    ]
    return schema_mentions, dict_return_lines

emit("RIGBY2D V4.3-A FAKE MCP INVENTORY")
emit("PROJECT=" + str(PROJECT))
emit("TESTS=" + str(TESTS))

files = sorted(TESTS.rglob("test_*.py"))
emit("TEST_FILE_COUNT=" + str(len(files)))

total = 0
for path in files:
    raw = path.read_bytes()
    try:
        tree = ast.parse(raw.decode("utf-8-sig"), filename=str(path))
    except Exception as exc:
        emit("PARSE_ERROR {} {}".format(path.relative_to(PROJECT), repr(exc)))
        continue

    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        methods = {
            n.name: n for n in cls.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        if "get_tool" not in methods:
            continue

        total += 1
        method = methods["get_tool"]
        schema_lines, dict_lines = method_report(method)
        rel = path.relative_to(PROJECT)

        emit("")
        emit("CLASS={}.{}".format(rel, cls.name))
        emit("GET_TOOL_LINE={}".format(method.lineno))
        emit("RETURN_DICT_LINES={}".format(dict_lines))
        emit("INPUT_SCHEMA_LITERAL_LINES={}".format(schema_lines))
        emit("GET_TOOL_SOURCE:")
        source_lines = raw.decode("utf-8-sig").splitlines()
        end = max(method.end_lineno, method.lineno)
        for number in range(method.lineno, end + 1):
            emit("{:5d}: {}".format(number, source_lines[number - 1]))

        for method_name in ("call_tool",):
            if method_name in methods:
                call_method = methods[method_name]
                emit("CALL_TOOL_LINE={}".format(call_method.lineno))

emit("")
emit("GET_TOOL_CLASS_COUNT=" + str(total))
emit("INVENTORY_COMPLETE=YES")

REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("REPORT=" + str(REPORT))
print("GET_TOOL_CLASS_COUNT=" + str(total))
print("INVENTORY_COMPLETE=YES")
