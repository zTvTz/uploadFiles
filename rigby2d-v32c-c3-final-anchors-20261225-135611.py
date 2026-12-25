import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
controller = root / "src/rigby2d_agent/execution_controller.py"
tests = root / "tests/test_execution_controller.py"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def extract(path, names):
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    found = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in names:
            found.append((node.name, node.lineno, node.end_lineno,
                          "\n".join(source.splitlines()[node.lineno-1:node.end_lineno])))
    return source, found

parts = ["=== V32C-C3 FINAL ANCHORS ==="]
for path, names in [
    (controller, {"__init__", "_make_loop", "_resume_unlocked", "run"}),
    (tests, {
        "FakeLLM", "FakeRuntime", "FakeRetriever", "FakeUnderstanding",
        "FakePlanner", "FakeLoop", "FakeResult", "controller", "run",
        "make_task", "make_step", "make_plan", "_make_interrupted_resume_task",
        "_ResumeFakeLoop", "_resume_controller", "_authorize_resume",
        "test_string_task_uses_task_understanding",
        "test_failed_step_replans_with_bounded_feedback",
        "test_resume_preserves_completed_steps_and_cumulative_unknown_calls",
    }),
]:
    source, found = extract(path, names)
    parts.append(f"\nFILE={path.relative_to(root)}")
    parts.append(f"SHA256={sha(path)}")
    for name, start, end, body in found:
        parts.append(f"\n--- {name} lines {start}-{end} ---\n{body}")

report = "\n".join(parts) + "\n"
out = Path(__file__).with_suffix(".txt")
out.write_text(report, encoding="utf-8")
print(f"REPORT={out}")
print(f"REPORT_BYTES={out.stat().st_size}")
print("INSPECTION_STATUS=SUCCESS")