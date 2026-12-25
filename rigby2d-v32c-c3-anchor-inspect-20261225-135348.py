import ast
import hashlib
import os
import traceback
from pathlib import Path

root = Path(os.environ["RIGBY_C3_PROJECT"])
report = Path(os.environ["RIGBY_C3_REPORT"])
controller = root / "src/rigby2d_agent/execution_controller.py"
tests = root / "tests/test_execution_controller.py"

lines = []

def emit(value=""):
    lines.append(str(value))

def inspect_file(path):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    tree = ast.parse(text)
    emit(f"\nFILE={path.relative_to(root)}")
    emit(f"SHA256={hashlib.sha256(raw).hexdigest()}")
    emit(f"BYTES={len(raw)}")
    return text, tree

try:
    ctext, ctree = inspect_file(controller)
    ttext, ttree = inspect_file(tests)

    emit("\n=== CONTROLLER METHODS ===")
    for node in ast.walk(ctree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in {
                "_make_loop", "_resume_unlocked", "run",
                "_create_escalation_session"
            }:
                emit(f"{node.name}: line={node.lineno}, end={node.end_lineno}")
                emit("".join(
                    f"{i}: {line}\n"
                    for i, line in enumerate(
                        ctext.splitlines()[node.lineno-1:node.end_lineno],
                        start=node.lineno
                    )
                ))

    anchors = {
        "make_loop": '''    def _make_loop(self, retrieval, event_callback=None):
''',
        "resume_reports": '''        reports = []
        completed = set()
''',
        "resume_loop": '''                loop = self._make_loop(
                    retrieval,
                    event_callback=event_callback,
                )
''',
        "run_try": '''        try:
            if isinstance(task, TaskDefinition):
''',
        "understand": '''                definition = await self.task_understanding.understand(task)
''',
        "plan": '''            plan = await self.dynamic_planner.plan(definition)
''',
        "run_loop": '''                    loop = self._make_loop(
                        retrieval,
                        event_callback=event_callback,
                    )
''',
        "replan": '''                    new_plan = await self.dynamic_planner.replan(
                        definition,
                        plan,
                        feedback,
                        current_state=current_state,
                    )
'''
    }

    emit("\n=== EXACT CONTROLLER ANCHOR COUNTS ===")
    for name, anchor in anchors.items():
        emit(f"{name}={ctext.count(anchor)}")

    emit("\n=== TEST MODULE TOP-LEVEL SYMBOLS ===")
    for node in ttree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            emit(f"{type(node).__name__} {node.name} line={node.lineno}")
        elif isinstance(node, ast.Import):
            emit("IMPORT " + ", ".join(x.name for x in node.names))
        elif isinstance(node, ast.ImportFrom):
            emit(f"FROM {node.module} IMPORT " +
                 ", ".join(x.name for x in node.names))

    emit("\n=== TEST FIXTURE NAME REFERENCES ===")
    names = sorted({
        node.id for node in ast.walk(ttree)
        if isinstance(node, ast.Name)
    })
    for name in names:
        if name.startswith(("Fake", "make_", "build_")) or name in {
            "ExecutionController", "TaskDefinition", "ExecutionPlan",
            "ExecutionStep", "pytest", "asyncio"
        }:
            emit(name)

    emit("\n=== REQUIRED C3 BASELINE CHECK ===")
    for name in (
        "_create_escalation_session",
        "test_c3_session_is_shared_across_task_phases",
        "test_c3_concurrent_runs_receive_independent_sessions",
        "test_c3_replanning_reuses_the_task_session",
    ):
        emit(f"{name} present in controller/tests: "
             f"{name in ctext or name in ttext}")

    emit("\nINSPECTION_STATUS=SUCCESS")

except Exception:
    emit("\nINSPECTION_STATUS=FAILED")
    emit(traceback.format_exc())

report.write_text("\n".join(lines) + "\n", encoding="utf-8")
