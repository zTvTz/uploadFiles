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
written = []

def log(x=""):
    R.append(str(x))

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def once(s, old, new, label):
    n = s.count(old)
    if n != 1:
        raise RuntimeError(f"{label}: expected one anchor, got {n}")
    return s.replace(old, new, 1)

def parse_methods(source):
    tree = ast.parse(source)
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef)
               and n.name == "ExecutionController")
    return {
        n.name: n for n in cls.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

def run_cmd(args, label):
    log(f"\n=== {label} ===")
    p = subprocess.run(
        args, cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, encoding="utf-8", errors="replace"
    )
    log(p.stdout.rstrip())
    log(f"EXIT_CODE={p.returncode}")
    if p.returncode:
        raise RuntimeError(f"{label} failed")

backup = None
new_test = ROOT / "tests/test_execution_controller_escalation_session.py"

try:
    log("=== V32C-C3 PATCH 3 ===")
    log(f"TIME={datetime.now().astimezone().isoformat()}")

    for p, expected in EXPECTED.items():
        actual = sha(p)
        log(f"BASELINE {p.relative_to(ROOT)}={actual}")
        if actual != expected:
            raise RuntimeError(f"Baseline hash mismatch: {p.name}")

    if new_test.exists():
        raise RuntimeError(f"Test file already exists: {new_test}")

    c = C.read_text(encoding="utf-8-sig")
    t = T.read_text(encoding="utf-8-sig")
    methods = parse_methods(c)

    for name in ("_make_loop", "_resume_unlocked", "run"):
        if name not in methods:
            raise RuntimeError(f"Missing controller method: {name}")

    # Replace loop factory and add a per-invocation session factory.
    old_loop = '''    def _make_loop(self, retrieval, event_callback=None):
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
    new_loop = '''    def _create_escalation_session(self):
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
    c = once(c, old_loop, new_loop, "_make_loop")

    methods = parse_methods(c)
    lines = c.splitlines(keepends=True)
    insertions = []

    # AST locate the two _make_loop calls.
    for method_name in ("_resume_unlocked", "run"):
        method = methods[method_name]
        calls = [
            n for n in ast.walk(method)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "_make_loop"
        ]
        if len(calls) != 1:
            raise RuntimeError(
                f"{method_name}: expected one _make_loop call, got {len(calls)}"
            )
        call = calls[0]
        existing = {kw.arg for kw in call.keywords}
        if "escalation_session" in existing or "task_id" in existing:
            raise RuntimeError(f"{method_name}: escalation kwargs already exist")
        indent = " " * (call.col_offset + 4)
        insertions.append((
            call.end_lineno - 1,
            [
                f"{indent}escalation_session=escalation_session,\n",
                f"{indent}task_id=task_id,\n",
            ],
            f"{method_name} loop kwargs",
        ))

    # Resume session is created immediately before reports initialization,
    # after the method's existing authorization checks.
    resume = methods["_resume_unlocked"]
    report_assignments = [
        n for n in ast.walk(resume)
        if isinstance(n, ast.Assign)
        and any(isinstance(x, ast.Name) and x.id == "reports"
                for x in n.targets)
    ]
    if len(report_assignments) != 1:
        raise RuntimeError(
            f"Resume reports assignment count={len(report_assignments)}"
        )
    report_node = report_assignments[0]
    indent = " " * report_node.col_offset
    insertions.append((
        report_node.lineno - 1,
        [
            f"{indent}# Authorization checks have completed before session creation.\n",
            f"{indent}escalation_session = self._create_escalation_session()\n",
            "\n",
        ],
        "resume session creation",
    ))

    # Normal run: find the try block whose first statement checks TaskDefinition.
    run_method = methods["run"]
    candidate_tries = []
    for n in ast.walk(run_method):
        if not isinstance(n, ast.Try) or not n.body:
            continue
        first = n.body[0]
        if not isinstance(first, ast.If):
            continue
        test = ast.dump(first.test)
        if "TaskDefinition" in test and "task" in test:
            candidate_tries.append(n)

    if len(candidate_tries) != 1:
        raise RuntimeError(
            f"Run entry try-block count={len(candidate_tries)}"
        )
    try_node = candidate_tries[0]
    indent = " " * (try_node.col_offset + 4)
    insertions.append((
        try_node.lineno,
        [
            f"{indent}# One escalation session per run invocation.\n",
            f"{indent}escalation_session = self._create_escalation_session()\n",
        ],
        "run session creation",
    ))

    # Apply line insertions bottom-up so original AST line numbers remain valid.
    for index, content, label in sorted(insertions, key=lambda x: x[0], reverse=True):
        log(f"INSERT {label} at source line {index + 1}")
        lines[index:index] = content
    c = "".join(lines)

    # Pass session to TaskUnderstanding only when supported.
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
    c = once(c, old, new, "TaskUnderstanding call")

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
    c = once(c, old, new, "Planner plan call")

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
    c = once(c, old, new, "Planner replan call")

    # Separate integration tests. Import existing fixtures without editing them.
    test_code = r'''
import asyncio

from test_execution_controller import (
    controller, run, make_plan, make_step, FakeLoop, FakeResult,
    _make_interrupted_resume_task, _authorize_resume, _resume_controller,
)

class SessionFactory:
    def __init__(self):
        self.sessions = []

    def create_escalation_session(self):
        session = object()
        self.sessions.append(session)
        return session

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
    factory = SessionFactory()
    instance.llm_client = factory
    return factory

def test_run_shares_one_session_across_phases():
    understanding = Understanding()
    planner = Planner()
    captured = []

    def factory(**options):
        captured.append(options)
        return FakeLoop(FakeResult())

    instance, _ = controller(
        understanding=understanding, planner=planner, factory=factory
    )
    sessions = attach(instance)
    report = run(instance.run("Inspect project", task_id="c3-run"))

    assert report.status == "needs_review"
    assert len(sessions.sessions) == 1
    session = sessions.sessions[0]
    assert understanding.seen == [(session, "c3-run")]
    assert planner.seen_plan == [(session, "c3-run")]
    assert captured[0]["escalation_session"] is session
    assert captured[0]["task_id"] == "c3-run"

def test_concurrent_runs_get_independent_sessions():
    understanding = Understanding()
    planner = Planner()
    captured = []

    def factory(**options):
        captured.append(options)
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
    assert {x["escalation_session"] for x in captured} == set(sessions.sessions)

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
    captured = []

    def factory(**options):
        captured.append(options)
        return FakeLoop(next(results))

    instance, _ = controller(
        understanding=understanding, planner=planner,
        factory=factory, max_replans=1
    )
    sessions = attach(instance)
    report = run(instance.run("Inspect project", task_id="c3-replan"))

    assert report.replans == 1
    assert report.status == "needs_review"
    session = sessions.sessions[0]
    assert planner.seen_plan == [(session, "c3-replan")]
    assert planner.seen_replan == [(session, "c3-replan")]
    assert all(x["escalation_session"] is session for x in captured)

def test_resume_uses_one_session_after_authorization(tmp_path):
    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    _authorize_resume(store, task_id, state)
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

    flow = ROOT / "src/rigby2d_agent/model_escalation_flow.py"
    session_file = ROOT / "src/rigby2d_agent/model_escalation_session.py"
    loop_file = ROOT / "src/rigby2d_agent/tool_execution_loop.py"
    understanding_file = ROOT / "src/rigby2d_agent/task_understanding.py"
    planner_file = ROOT / "src/rigby2d_agent/dynamic_planner.py"

    dependency_checks = {
        flow: (
            "complete_with_model_escalation",
            "request_escalation",
        ),
        session_file: (
            "class ModelEscalationSession",
            "def request_escalation",
        ),
        loop_file: (
            "escalation_session:",
            "request_escalation",
            "MODEL_ESCALATION_TOOL_NAME",
        ),
        understanding_file: (
            "escalation_session",
            "complete_with_model_escalation",
        ),
        planner_file: (
            "escalation_session",
            "complete_with_model_escalation",
        ),
    }

    for path, markers in dependency_checks.items():
        if not path.is_file():
            raise RuntimeError(f"Missing dependency file: {path.name}")
        content = path.read_text(encoding="utf-8-sig")
        ast.parse(content)
        for marker in markers:
            if marker not in content:
                raise RuntimeError(
                    f"Dependency validation failed: {path.name}, marker={marker}"
                )
        log(f"DEPENDENCY_OK {path.name} SHA256={sha(path)}")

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
        run_cmd([
            py, "-m", "pytest", "-q",
            "tests/test_execution_controller.py",
            "tests/test_execution_controller_escalation_session.py",
            "tests/test_tool_execution_escalation.py",
            "tests/test_model_escalation_flow.py",
        ], "TARGETED TESTS")
        run_cmd([py, "-m", "pytest", "-q"], "FULL TEST SUITE")
        run_cmd(["git", "diff", "--check"], "GIT DIFF CHECK")

        log("IMPLEMENTATION_STATUS=SUCCESS")
        log("GIT_STAGING=NOT_PERFORMED")
        log("GIT_COMMIT=NOT_PERFORMED")
        log("GIT_RESET=NOT_PERFORMED")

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
                log(f"ROLLBACK_HASH_MISMATCH {p.name}")
        raise

except Exception as exc:
    log(f"ERROR={type(exc).__name__}: {exc}")
    log(traceback.format_exc())
    log("IMPLEMENTATION_STATUS=FAILED")
finally:
    OUT.write_text("\n".join(R) + "\n", encoding="utf-8")

print(f"REPORT={OUT}")
print(f"REPORT_BYTES={OUT.stat().st_size}")
print("\n".join(R[-35:]))
if "IMPLEMENTATION_STATUS=SUCCESS" not in R:
    sys.exit(1)