import ast
import hashlib
import shutil
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(__file__).with_suffix(".txt")
C = ROOT / "src/rigby2d_agent/execution_controller.py"
T = ROOT / "tests/test_execution_controller.py"
EXPECTED = {
    C: "f2b9b86965e879dd5b78ba08dfa26d4638de83274762f4f9a898d020494e77c6",
    T: "6fffd8fffab809fb41a19aac817b2ea88fe06e01b2f6d1f30c426da0e171f61a",
}
R = []

def log(x=""):
    R.append(str(x))

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        raise RuntimeError(f"{name}: expected 1 anchor, got {n}")
    return s.replace(old, new, 1)

def run(args, name):
    log(f"\n=== {name} ===")
    p = subprocess.run(
        args, cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, encoding="utf-8", errors="replace"
    )
    log(p.stdout.rstrip())
    log(f"EXIT_CODE={p.returncode}")
    if p.returncode:
        raise RuntimeError(f"{name} failed")
    
backup = None
written = []
try:
    log("=== V32C-C3 PATCH 2 ===")
    log(f"TIME={datetime.now().astimezone().isoformat()}")

    for p, expected in EXPECTED.items():
        actual = sha(p)
        log(f"BASELINE {p.relative_to(ROOT)}={actual}")
        if actual != expected:
            raise RuntimeError(f"Baseline mismatch: {p.name}")

    c = C.read_text(encoding="utf-8-sig")
    t = T.read_text(encoding="utf-8-sig")

    tree = ast.parse(c)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == "ExecutionController")
    methods = {n.name for n in cls.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if not {"_make_loop", "_resume_unlocked", "run"}.issubset(methods):
        raise RuntimeError("Required controller methods missing")

    # Extend the loop factory without changing legacy factory kwargs.
    old = '''    def _make_loop(self, retrieval, event_callback=None):
        options = {
            "llm_client": self.llm_client,
            "mcp_runtime": self.mcp_runtime,
            "retrieval": retrieval,
            "max_rounds": self.max_rounds_per_step,
            "max_tool_calls": self.max_tool_calls_per_step,
            "temperature": self.temperature,
            "max_output_tokens": self.max_output_tokens,
            "allow_project_edits": self.allow_project_edits,
            "allow_destructive_actions": self.allow_destructive_actions,
        }

        # Do not alter legacy factory calls when persistence is disabled.
        if event_callback is not None:
            options["event_callback"] = event_callback

        return self.execution_loop_factory(**options)
'''
    new = '''    def _create_escalation_session(self):
        factory = getattr(self.llm_client, "create_escalation_session", None)
        if not callable(factory):
            return None
        return factory()

    def _make_loop(
        self,
        retrieval,
        event_callback=None,
        *,
        escalation_session=None,
        task_id=None,
    ):
        options = {
            "llm_client": self.llm_client,
            "mcp_runtime": self.mcp_runtime,
            "retrieval": retrieval,
            "max_rounds": self.max_rounds_per_step,
            "max_tool_calls": self.max_tool_calls_per_step,
            "temperature": self.temperature,
            "max_output_tokens": self.max_output_tokens,
            "allow_project_edits": self.allow_project_edits,
            "allow_destructive_actions": self.allow_destructive_actions,
        }
        if event_callback is not None:
            options["event_callback"] = event_callback
        if escalation_session is not None:
            options["escalation_session"] = escalation_session
            options["task_id"] = task_id
        return self.execution_loop_factory(**options)
'''
    c = once(c, old, new, "_make_loop")

    # Resume insertion: this anchor is after all authorization checks.
    resume_anchor = '''        reports = []
        completed = set()
'''
    resume_new = '''        # Authorization and persisted-state validation have completed.
        escalation_session = self._create_escalation_session()

        reports = []
        completed = set()
'''
    c = once(c, resume_anchor, resume_new, "resume session")

    # Locate each method's own loop call using AST source ranges.
    tree = ast.parse(c)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == "ExecutionController")
    methods_by_name = {
        n.name: n for n in cls.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    lines = c.splitlines(keepends=True)

    def method_text(name):
        node = methods_by_name[name]
        return "".join(lines[node.lineno-1:node.end_lineno]), node.lineno

    # Resume loop call has event_callback and no extra kwargs.
    resume_text, resume_start = method_text("_resume_unlocked")
    resume_call = '''            loop = self._make_loop(
                retrieval,
                event_callback=event_callback,
            )'''
    resume_call_new = '''            loop = self._make_loop(
                retrieval,
                event_callback=event_callback,
                escalation_session=escalation_session,
                task_id=task_id,
            )'''
    if resume_text.count(resume_call) != 1:
        raise RuntimeError(
            f"Resume loop anchor count={resume_text.count(resume_call)}"
        )
    resume_text = resume_text.replace(resume_call, resume_call_new, 1)

    # Normal run has a separately-indented loop call.
    run_text, run_start = method_text("run")
    run_call = '''                    loop = self._make_loop(retrieval,event_callback=event_callback)'''
    # Accept the actual multiline call after whitespace normalization only
    # within this method's source.
    run_call_actual = '''                    loop = self._make_loop(
                        retrieval, event_callback=event_callback
                    )'''
    run_call_new = '''                    loop = self._make_loop(
                        retrieval,
                        event_callback=event_callback,
                        escalation_session=escalation_session,
                        task_id=task_id,
                    )'''
    if run_text.count(run_call_actual) != 1:
        # Report the actual nearby source instead of guessing.
        idx = run_text.find("self._make_loop(")
        excerpt = run_text[max(0, idx-100):idx+260] if idx >= 0 else "NOT FOUND"
        raise RuntimeError(
            "Run loop anchor mismatch. Actual excerpt:\n" + excerpt
        )
    run_text = run_text.replace(run_call_actual, run_call_new, 1)

    # Reconstruct controller using AST line spans; line positions remain valid
    # because both replacements preserve line count except added kwargs.
    # Reparse and replace method blocks from bottom to top.
    replacements = [
        (resume_start, methods_by_name["_resume_unlocked"].end_lineno, resume_text),
        (run_start, methods_by_name["run"].end_lineno, run_text),
    ]
    for start, end, body in sorted(replacements, reverse=True):
        lines[start-1:end] = body.splitlines(keepends=True)
    c = "".join(lines)

    # Run-level session created once before task understanding.
    run_anchor = '''        try:
            if isinstance(task, TaskDefinition):
'''
    run_new = '''        try:
            # One session per run invocation, shared across all phases.
            escalation_session = self._create_escalation_session()
            if isinstance(task, TaskDefinition):
'''
    c = once(c, run_anchor, run_new, "run session")

    old = '''                definition = await self.task_understanding.understand(task)
'''
    new = '''                if escalation_session is None:
                    definition = await self.task_understanding.understand(task)
                else:
                    definition = await self.task_understanding.understand(
                        task,
                        escalation_session=escalation_session,
                        task_id=task_id,
                    )
'''
    c = once(c, old, new, "understand")

    old = '''            plan = await self.dynamic_planner.plan(definition)
'''
    new = '''            if escalation_session is None:
                plan = await self.dynamic_planner.plan(definition)
            else:
                plan = await self.dynamic_planner.plan(
                    definition,
                    escalation_session=escalation_session,
                    task_id=task_id,
                )
'''
    c = once(c, old, new, "plan")

    old = '''                    new_plan = await self.dynamic_planner.replan(
                        definition,
                        plan,
                        feedback,
                        current_state=current_state,
                    )
'''
    new = '''                    if escalation_session is None:
                        new_plan = await self.dynamic_planner.replan(
                            definition,
                            plan,
                            feedback,
                            current_state=current_state,
                        )
                    else:
                        new_plan = await self.dynamic_planner.replan(
                            definition,
                            plan,
                            feedback,
                            current_state=current_state,
                            escalation_session=escalation_session,
                            task_id=task_id,
                        )
'''
    c = once(c, old, new, "replan")

    # Add isolated tests in a separate file to avoid altering established fixtures.
    new_test = ROOT / "tests/test_execution_controller_escalation_session.py"
    if new_test.exists():
        raise RuntimeError("Dedicated C3 test file already exists.")

    test_code = r'''
import asyncio
import pytest

from rigby2d_agent.execution_controller import ExecutionController
from test_execution_controller import (
    controller, run, make_plan, make_step, FakeLoop, FakeResult,
    _make_interrupted_resume_task, _authorize_resume, _resume_controller,
)

class SessionFactory:
    def __init__(self):
        self.sessions = []

    def create_escalation_session(self):
        value = object()
        self.sessions.append(value)
        return value

class Understanding:
    def __init__(self):
        self.seen = []

    async def understand(self, task, *, escalation_session=None, task_id=None):
        self.seen.append((escalation_session, task_id))
        from test_execution_controller import make_task
        return make_task(original_request=task)

class Planner:
    def __init__(self, replanned=None):
        self.seen_plan = []
        self.seen_replan = []
        self.replanned = replanned

    async def plan(self, task, *, escalation_session=None, task_id=None):
        self.seen_plan.append((escalation_session, task_id))
        return make_plan()

    async def replan(self, task, current_plan, feedback, *, current_state=None,
                     escalation_session=None, task_id=None):
        self.seen_replan.append((escalation_session, task_id))
        if self.replanned is None:
            raise RuntimeError("No replan result configured")
        return self.replanned

def attach(instance):
    f = SessionFactory()
    instance.llm_client = f
    return f

def test_run_shares_one_session_across_understanding_plan_and_loop():
    understanding = Understanding()
    planner = Planner()
    options_seen = []

    def factory(**options):
        options_seen.append(options)
        return FakeLoop(FakeResult())

    instance, _ = controller(
        understanding=understanding, planner=planner, factory=factory
    )
    sessions = attach(instance)
    report = run(instance.run("Inspect project", task_id="c3-run"))
    assert report.status == "needs_review"
    assert len(sessions.sessions) == 1
    s = sessions.sessions[0]
    assert understanding.seen == [(s, "c3-run")]
    assert planner.seen_plan == [(s, "c3-run")]
    assert options_seen[0]["escalation_session"] is s
    assert options_seen[0]["task_id"] == "c3-run"

def test_concurrent_runs_get_independent_sessions():
    understanding = Understanding()
    planner = Planner()
    options_seen = []

    def factory(**options):
        options_seen.append(options)
        return FakeLoop(FakeResult())

    instance, _ = controller(
        understanding=understanding, planner=planner, factory=factory
    )
    sessions = attach(instance)

    async def both():
        return await asyncio.gather(
            instance.run("Task A", task_id="c3-a"),
            instance.run("Task B", task_id="c3-b"),
        )

    reports = run(both())
    assert all(r.status == "needs_review" for r in reports)
    assert len(sessions.sessions) == 2
    assert sessions.sessions[0] is not sessions.sessions[1]
    assert {x[0] for x in understanding.seen} == set(sessions.sessions)
    assert {x["escalation_session"] for x in options_seen} == set(sessions.sessions)

def test_replan_reuses_the_same_session():
    revised = make_plan(
        [make_step("inspect", objective="Alternate inspection")], revision=2
    )
    understanding = Understanding()
    planner = Planner(replanned=revised)
    results = iter([
        FakeResult(status="incomplete", final_message="Incomplete"),
        FakeResult(),
    ])
    options_seen = []

    def factory(**options):
        options_seen.append(options)
        return FakeLoop(next(results))

    instance, _ = controller(
        understanding=understanding, planner=planner,
        factory=factory, max_replans=1
    )
    sessions = attach(instance)
    report = run(instance.run("Inspect project", task_id="c3-replan"))
    assert report.replans == 1
    assert report.status == "needs_review"
    s = sessions.sessions[0]
    assert planner.seen_plan == [(s, "c3-replan")]
    assert planner.seen_replan == [(s, "c3-replan")]
    assert all(x["escalation_session"] is s for x in options_seen)

def test_resume_uses_one_fresh_session_after_authorization(tmp_path):
    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)
    instance, loops = _resume_controller(store, FakeResult())
    sessions = attach(instance)
    report = run(instance.resume(task_id))
    assert report.status == "needs_review"
    assert len(sessions.sessions) == 1
    assert len(loops) == 1
    assert loops[0].options["escalation_session"] is sessions.sessions[0]
    assert loops[0].options["task_id"] == task_id
'''
    ast.parse(c)
    ast.parse(test_code)

    # Confirm integration modules support these optional arguments.
    flow = ROOT / "src/rigby2d_agent/model_escalation_flow.py"
    loop_file = ROOT / "src/rigby2d_agent/tool_execution_loop.py"
    for p, marker in [
        (flow, "escalation_session"),
        (loop_file, "escalation_session"),
    ]:
        if marker not in p.read_text(encoding="utf-8-sig"):
            raise RuntimeError(f"Required C1/C2 integration missing: {p.name}")

    backup = ROOT / "backups" / (
        "v32c-c3-controller-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(C, backup / C.name)
    shutil.copy2(T, backup / T.name)
    log(f"BACKUP={backup}")

    try:
        C.write_text(c, encoding="utf-8", newline="")
        written.append(C)
        new_test.write_text(test_code.lstrip(), encoding="utf-8", newline="")
        written.append(new_test)

        ast.parse(C.read_text(encoding="utf-8"))
        ast.parse(new_test.read_text(encoding="utf-8"))
        log(f"CONTROLLER_SHA256={sha(C)}")
        log(f"NEW_TEST_SHA256={sha(new_test)}")

        py = sys.executable
        run([py, "-m", "pytest", "-q",
             "tests/test_execution_controller.py",
             "tests/test_execution_controller_escalation_session.py",
             "tests/test_tool_execution_escalation.py",
             "tests/test_model_escalation_flow.py"], "TARGETED TESTS")
        run([py, "-m", "pytest", "-q"], "FULL TEST SUITE")
        run(["git", "diff", "--check"], "GIT DIFF CHECK")
        log("IMPLEMENTATION_STATUS=SUCCESS")
        log("GIT_STAGING=NOT_PERFORMED")
        log("GIT_COMMIT=NOT_PERFORMED")
    except Exception:
        log("ROLLBACK=STARTED")
        for p in reversed(written):
            if p == new_test:
                p.unlink(missing_ok=True)
            else:
                shutil.copy2(backup / p.name, p)
        for p, expected in EXPECTED.items():
            actual = sha(p)
            log(f"RESTORED {p.name}={actual}")
            if actual != expected:
                log("ROLLBACK_HASH_MISMATCH")
        raise

except Exception as e:
    log(f"ERROR={type(e).__name__}: {e}")
    log(traceback.format_exc())
    log("IMPLEMENTATION_STATUS=FAILED")
finally:
    OUT.write_text("\n".join(R) + "\n", encoding="utf-8")

print(f"REPORT={OUT}")
print(f"REPORT_BYTES={OUT.stat().st_size}")
print("\n".join(R[-25:]))
if "IMPLEMENTATION_STATUS=SUCCESS" not in R:
    sys.exit(1)