import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    root / "src/rigby2d_agent/model_escalation_flow.py",
    root / "src/rigby2d_agent/model_escalation_session.py",
    root / "src/rigby2d_agent/tool_execution_loop.py",
    root / "src/rigby2d_agent/task_understanding.py",
    root / "src/rigby2d_agent/dynamic_planner.py",
]

terms = (
    "escalation_session",
    "complete_with_model_escalation",
    "request_escalation",
    "ModelEscalationSession",
    "MODEL_ESCALATION_TOOL_NAME",
)

for path in targets:
    print(f"\n===== {path.relative_to(root)} =====")
    if not path.is_file():
        print("STATUS=MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    print("SHA256=" + hashlib.sha256(raw).hexdigest())
    print("BYTES=" + str(len(raw)))

    try:
        tree = ast.parse(source)
        print("AST=PASS")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if any(term.lower() in node.name.lower() for term in terms):
                    print(f"SYMBOL {node.name} L{node.lineno}-{node.end_lineno}")
    except SyntaxError as exc:
        print(f"AST=FAIL {exc}")

    lines = source.splitlines()
    for i, line in enumerate(lines, 1):
        if any(term in line for term in terms):
            print(f"L{i}: {line[:240]}")