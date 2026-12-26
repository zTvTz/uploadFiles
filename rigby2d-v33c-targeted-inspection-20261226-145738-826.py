from pathlib import Path
import ast
import hashlib

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:\杂物\uploadFiles")
STAMP = "20261226-145738-826"
REPORT = OUT / f"rigby2d-v33c-targeted-inspection-{STAMP}.txt"

SOURCE_METHODS = {
    "execution_controller.py": {
        "ExecutionController": {
            "__init__", "_make_loop", "_resume_unlocked", "resume",
        },
    },
    "tool_execution_loop.py": {
        "ToolExecutionLoop": {"__init__", "run"},
    },
    "model_escalation_session.py": {
        "ModelEscalationSession": {
            "__init__", "request_escalation", "complete",
        },
    },
    "model_escalation_handoff.py": {
        "ModelEscalationHandoffStore": {
            "create", "load", "claim", "renew_claim",
            "reclaim_expired", "complete", "abandon",
        },
    },
}

TEST_FILES = [
    "test_execution_controller_escalation_session.py",
    "test_tool_execution_escalation.py",
    "test_model_escalation_integration.py",
    "test_model_escalation_handoff.py",
    "test_execution_controller.py",
]

out = []

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def emit_source(path, class_methods):
    raw = path.read_text(encoding="utf-8")
    tree = ast.parse(raw, filename=str(path))
    lines = raw.splitlines()

    out.extend(["", "=" * 90, "SOURCE: " + str(path),
                "SHA256: " + sha(path)])

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if node.name not in class_methods:
            continue

        out.extend(["", "CLASS: " + node.name])
        wanted = class_methods[node.name]

        for member in node.body:
            if not isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if member.name not in wanted:
                continue

            out.extend([
                "",
                f"METHOD {member.name} lines {member.lineno}-{member.end_lineno}",
                "\n".join(lines[member.lineno - 1:member.end_lineno]),
            ])

def emit_tests(path):
    raw = path.read_text(encoding="utf-8")
    tree = ast.parse(raw, filename=str(path))
    lines = raw.splitlines()

    out.extend(["", "=" * 90, "TEST: " + str(path),
                "SHA256: " + sha(path), "[IMPORTS]"])

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.extend(lines[node.lineno - 1:node.end_lineno])

    out.append("[TEST FUNCTIONS]")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = node.name.lower()
            if any(k in name for k in (
                "escalat", "handoff", "resume", "retry",
                "interrupt", "recover", "restart",
            )):
                out.extend([
                    "",
                    f"TEST {node.name} lines {node.lineno}-{node.end_lineno}",
                    "\n".join(lines[node.lineno - 1:node.end_lineno]),
                ])

        elif isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = member.name.lower()
                    if any(k in name for k in (
                        "escalat", "handoff", "resume", "retry",
                        "interrupt", "recover", "restart",
                    )):
                        out.extend([
                            "",
                            f"TEST {node.name}.{member.name} "
                            f"lines {member.lineno}-{member.end_lineno}",
                            "\n".join(lines[member.lineno - 1:member.end_lineno]),
                        ])

for filename, classes in SOURCE_METHODS.items():
    path = ROOT / "src" / "rigby2d_agent" / filename
    if not path.is_file():
        out.append("MISSING SOURCE: " + str(path))
        continue
    emit_source(path, classes)

for filename in TEST_FILES:
    path = ROOT / "tests" / filename
    if path.is_file():
        emit_tests(path)
    else:
        out.append("MISSING TEST: " + str(path))

REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
print("REPORT:", REPORT)
print("BYTES:", REPORT.stat().st_size)
