from pathlib import Path
import ast
import hashlib

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(__file__).with_suffix(".txt")

def emit_file(rel, ranges=None, full=False):
    path = ROOT / rel
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    lines = text.splitlines()
    print("=" * 100)
    print(f"FILE={rel}")
    print(f"SHA256={hashlib.sha256(raw).hexdigest()}")
    print(f"BYTES={len(raw)}")
    if full:
        selected = [(1, len(lines))]
    else:
        selected = ranges or []
    for start, end in selected:
        print(f"\n--- LINES {start}-{min(end, len(lines))} ---")
        for n in range(start, min(end, len(lines)) + 1):
            print(f"{n:5}: {lines[n-1]}")

def emit_ast_classes(rel, names):
    path = ROOT / rel
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    lines = source.splitlines()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            print("=" * 100)
            print(f"AST={rel}:{node.name}:{node.lineno}-{node.end_lineno}")
            for n in range(node.lineno, node.end_lineno + 1):
                print(f"{n:5}: {lines[n-1]}")

parts = []
import contextlib
import io

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    emit_file("src/rigby2d_agent/model_escalation_session.py", [(1, 30)])
    emit_file("src/rigby2d_agent/model_escalation.py", [(1, 100)])
    emit_ast_classes(
        "src/rigby2d_agent/model_escalation.py",
        {"ModelEscalationEvent", "ModelEscalationRequest", "ModelTier", "ModelUsagePolicy"},
    )
    emit_file("src/rigby2d_agent/execution_controller.py", [(1, 85)])
    emit_file("tests/test_execution_controller_escalation_session.py", full=True)
    emit_file("tests/test_model_escalation_session.py", full=True)

OUT.write_text(buf.getvalue(), encoding="utf-8")
print(f"REPORT={OUT}")
print(f"REPORT_SHA256={hashlib.sha256(OUT.read_bytes()).hexdigest()}")

