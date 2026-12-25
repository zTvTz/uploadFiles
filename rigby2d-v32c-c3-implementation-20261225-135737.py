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
CONTROLLER = ROOT / "src/rigby2d_agent/execution_controller.py"
TESTS = ROOT / "tests/test_execution_controller.py"
EXPECTED = {
    CONTROLLER: "f2b9b86965e879dd5b78ba08dfa26d4638de83274762f4f9a898d020494e77c6",
    TESTS: "6fffd8fffab809fb41a19aac817b2ea88fe06e01b2f6d1f30c426da0e171f61a",
}
report = []

def log(s=""):
    report.append(str(s))

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def run_cmd(args, label):
    log(f"\n=== {label} ===")
    p = subprocess.run(
        args, cwd=str(ROOT), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace"
    )
    log(p.stdout.rstrip())
    log(f"EXIT_CODE={p.returncode}")
    return p.returncode

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one anchor, found {count}")
    return source.replace(old, new, 1)

backup = None
written = []
try:
    log("=== V32C-C3 IMPLEMENTATION ===")
    log(f"TIME={datetime.now().astimezone().isoformat()}")
    log(f"PROJECT={ROOT}")

    for path, expected in EXPECTED.items():
        actual = digest(path)
        log(f"BASELINE {path.relative_to(ROOT)} SHA256={actual}")
        if actual != expected:
            raise RuntimeError(
                f"Baseline hash mismatch for {path.name}; no files changed."
            )

    controller = CONTROLLER.read_text(encoding="utf-8-sig")
    tests = TESTS.read_text(encoding="utf-8-sig")

    # Confirm structural anchors before creating a backup.
    tree = ast.parse(controller)
    cls = next(
        (n for n in tree.body if isinstance(n, ast.ClassDef)
         and n.name == "ExecutionController"), None
    )
    if cls is None:
        raise RuntimeError("ExecutionController class not found.")
    method_names = {
        n.name for n in cls.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    required = {"_make_loop", "_resume_unlocked", "run"}
    if not required.issubset(method_names):
        raise RuntimeError(f"Controller methods missing: {required - method_names}")

    # Add a per-invocation session factory. No controller-level session state.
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

        # Preserve legacy factory arguments when escalation is unavailable.
        if event_callback is not None:
            options["event_callback"] = event_callback
        if escalation_session is not None:
            options["escalation_session"] = escalation_session
            options["task_id"] = task_id

        return self.execution_loop_factory(**options)
'''
    controller = replace_once(controller, old_loop, new_loop, "_make_loop replacement")

    # Resume: create a fresh session only after all persisted authorization,
    # revision, step-status and retry-authorization checks have succeeded.
    resume_anchor = '''        reports = []
        completed = set()
        for step in plan.steps:
'''
    resume_replacement = '''        # Resume authorization and persisted-state validation are complete.
        # A resumed invocation gets its own session; completed steps stay untouched.
        escalation_session = self._create_escalation_session()

        reports = []
        completed = set()
        for step in plan.steps:
'''
    controller = replace_once(
        controller, resume_anchor, resume_replacement,
        "resume session insertion"
    )

    # Both resume and normal run have exactly one loop-construction anchor.
    loop_anchor = '''                loop = self._make_loop(
                    retrieval,
                    event_callback=event_callback,
                )
'''
    loop_replacement = '''                loop = self._make_loop(
                    retrieval,
                    event_callback=event_callback,
                    escalation_session=escalation_session,
                    task_id=task_id,
                )
'''
    if controller.count(loop_anchor) != 2:
        raise RuntimeError(
            "Expected exactly two loop construction anchors after resume insertion; "
            f"found {controller.count(loop_anchor)}"
        )
    controller = controller.replace(loop_anchor, loop_replacement)

    # Normal run: one session spans understanding, planning, all steps and replans.
    run_anchor = '''        try:
            if isinstance(task, TaskDefinition):
'''
    run_replacement = '''        try:
            # Session lifetime is exactly this run() invocation.
            escalation_session = self._create_escalation_session()

            if isinstance(task, TaskDefinition):
'''
    controller = replace_once(controller, run_anchor, run_replacement, "run session creation")

    understand_old = '''                definition = await self.task_understanding.understand(task)
'''
    understand_new = '''                if escalation_session is None:
                    definition = await self.task_understanding.understand(task)
                else:
                    definition = await self.task_understanding.understand(
                        task,
                        escalation_session=escalation_session,
                        task_id=task_id,
                    )
'''
    controller = replace_once(controller, understand_old, understand_new, "understand call")

    plan_old = '''            plan = await self.dynamic_planner.plan(definition)
'''
    plan_new = '''            if escalation_session is None:
                plan = await self.dynamic_planner.plan(definition)
            else:
                plan = await self.dynamic_planner.plan(
                    definition,
                    escalation_session=escalation_session,
                    task_id=task_id,
                )
'''
    controller = replace_once(controller, plan_old, plan_new, "initial plan call")

    replan_old = '''                    new_plan = await self.dynamic_planner.replan(
                        definition,
                        plan,
                        feedback,
                        current_state=current_state,
                    )
'''
    replan_new = '''                    if escalation_session is None:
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
    controller = replace_once(controller, replan_old, replan_new, "replan call")

    # Add focused controller integration tests using the actual test module fixtures.
    if "test_c3_session_is_shared_across_task_phases" in tests:
        raise RuntimeError("C3 tests already exist; refusing duplicate append.")

    tests_append = '''

# V3.2-C3: ExecutionController owns one escalation session per invocation.
class _C3SessionFactory:
    def __init__(self):
        self.sessions = []

    def create_escalation_session(self):
        session = object()
        self.sessions.append(session)
        return session


class _C3Understanding:
    def __init__(self):
        self.sessions = []

    async def understand(self, task, *, escalation_session=None, task_id=None):
        self.sessions.append((escalation_session, task_id))
        return make_task(original_request=task)


class _C3Planner:
    def __init__(self, initial=None, replanned=None):
        self.initial = initial or make_plan()
        self.replanned = replanned
        self.plan_sessions = []
        self.replan_sessions = []

    async def plan(self, task, *, escalation_session=None, task_id=None):
        self.plan_sessions.append((escalation_session, task_id))
        return self.initial

    async def replan(
        self, task, current_plan, feedback, *,
        current_state=None, escalation_session=None, task_id=None
    ):
        self.replan_sessions.append((escalation_session, task_id))
        if self.replanned is None:
            raise RuntimeError("No C3 replan configured.")
        return self.replanned


def _c3_attach_session_factory(instance):
    factory = _C3SessionFactory()
    instance.llm_client = factory
    return factory


def test_c3_session_is_shared_across_task_phases():
    understanding = _C3Understanding()
    planner = _C3Planner()
    captured = []

    def factory(**options):
        captured.append(options)
        return FakeLoop(FakeResult())

    instance, _ = controller(
        understanding=understanding,
        planner=planner,
        factory=factory,
    )
    session_factory = _c3_attach_session_factory(instance)
    report = run(instance.run("Inspect the project.", task_id="c3-shared"))

    assert report.status == "needs_review"
    assert len(session_factory.sessions) == 1
    session = session_factory.sessions[0]
    assert understanding.sessions == [(session, "c3-shared")]
    assert planner.plan_sessions == [(session, "c3-shared")]
    assert captured[0]["escalation_session"] is session
    assert captured[0]["task_id"] == "c3-shared"


def test_c3_concurrent_runs_receive_independent_sessions():
    understanding = _C3Understanding()
    planner = _C3Planner()
    captured = []

    def factory(**options):
        captured.append(options)
        return FakeLoop(FakeResult())

    instance, _ = controller(
        understanding=understanding,
        planner=planner,
        factory=factory,
    )
    session_factory = _c3_attach_session_factory(instance)

    async def execute_both():
        return await asyncio.gather(
            instance.run("First task.", task_id="c3-first"),
            instance.run("Second task.", task_id="c3-second"),
        )

    reports = run(execute_both())
    assert all(item.status == "needs_review" for item in reports)
    assert len(session_factory.sessions) == 2
    first, second = session_factory.sessions
    assert first is not second
    assert {item[0] for item in understanding.sessions} == {first, second}
    assert {item[0] for item in planner.plan_sessions} == {first, second}
    assert {item["escalation_session"] for item in captured} == {first, second}


def test_c3_replanning_reuses_the_task_session():
    replanned = make_plan(
        [make_step("inspect", objective="Inspect using another approach.")],
        revision=2,
    )
    planner = _C3Planner(replanned=replanned)
    understanding = _C3Understanding()
    results = iter([
        FakeResult(status="incomplete", final_message="Not complete."),
        FakeResult(),
    ])
    captured = []

    def factory(**options):
        captured.append(options)
        return FakeLoop(next(results))

    instance, _ = controller(
        understanding=understanding,
        planner=planner,
        factory=factory,
        max_replans=1,
    )
    session_factory = _c3_attach_session_factory(instance)
    report = run(instance.run("Inspect the project.", task_id="c3-replan"))

    assert report.replans == 1
    assert report.status == "needs_review"
    session = session_factory.sessions[0]
    assert planner.plan_sessions == [(session, "c3-replan")]
    assert planner.replan_sessions == [(session, "c3-replan")]
    assert len(captured) == 2
    assert all(item["escalation_session"] is session for item in captured)


def test_c3_resume_creates_session_only_for_authorized_resume():
    import pytest
    # First verify that an unauthorized resume does not create a session.
    with pytest.TempPathFactory() if False else _c3_noop_context():
        pass


class _c3_noop_context:
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False
'''
    # Replace the placeholder resume test with a normal pytest tmp_path test.
    tests_append = tests_append.replace(
'''def test_c3_resume_creates_session_only_for_authorized_resume():
    import pytest
    # First verify that an unauthorized resume does not create a session.
    with pytest.TempPathFactory() if False else _c3_noop_context():
        pass


class _c3_noop_context:
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False
''',
'''def test_c3_resume_uses_one_session_after_authorization(tmp_path):
    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    instance, loops = _resume_controller(store, FakeResult())
    session_factory = _c3_attach_session_factory(instance)
    report = run(instance.resume(task_id))

    assert report.status == "needs_review"
    assert len(session_factory.sessions) == 1
    assert len(loops) == 1
    assert loops[0].options["escalation_session"] is session_factory.sessions[0]
    assert loops[0].options["task_id"] == task_id
'''
    )
    tests = tests.rstrip() + tests_append + "\n"

    # Parse before writing and confirm the expected methods/test definitions.
    ast.parse(controller)
    ast.parse(tests)
    if controller.count("def _create_escalation_session(self):") != 1:
        raise RuntimeError("Session factory method count is not one.")
    for marker in (
        "test_c3_session_is_shared_across_task_phases",
        "test_c3_concurrent_runs_receive_independent_sessions",
        "test_c3_replanning_reuses_the_task_session",
        "test_c3_resume_uses_one_session_after_authorization",
    ):
        if tests.count(marker) != 1:
            raise RuntimeError(f"Test marker count invalid: {marker}")

    # Backup only after every anchor and generated source passes preflight.
    backup = ROOT / "backups" / f"v32c-c3-controller-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(CONTROLLER, backup / CONTROLLER.name)
    shutil.copy2(TESTS, backup / TESTS.name)
    log(f"BACKUP={backup}")

    try:
        CONTROLLER.write_text(controller, encoding="utf-8", newline="")
        written.append(CONTROLLER)
        TESTS.write_text(tests, encoding="utf-8", newline="")
        written.append(TESTS)

        # Re-read, parse and hash after writes.
        ast.parse(CONTROLLER.read_text(encoding="utf-8"))
        ast.parse(TESTS.read_text(encoding="utf-8"))
        log(f"CONTROLLER_SHA256={digest(CONTROLLER)}")
        log(f"TESTS_SHA256={digest(TESTS)}")

        py = sys.executable
        targeted = run_cmd([
            py, "-m", "pytest", "-q",
            "tests/test_execution_controller.py",
            "tests/test_tool_execution_escalation.py",
            "tests/test_model_escalation_flow.py",
        ], "TARGETED TESTS")
        if targeted != 0:
            raise RuntimeError("Targeted tests failed.")

        full = run_cmd([py, "-m", "pytest", "-q"], "FULL TEST SUITE")
        if full != 0:
            raise RuntimeError("Full test suite failed.")

        diff = run_cmd(["git", "diff", "--check"], "GIT DIFF CHECK")
        if diff != 0:
            raise RuntimeError("git diff --check failed.")

        log("\nIMPLEMENTATION_STATUS=SUCCESS")
        log("ROLLBACK=NOT_REQUIRED")
        log("GIT_STAGING=NOT_PERFORMED")
        log("GIT_COMMIT=NOT_PERFORMED")
        log("GIT_RESET=NOT_PERFORMED")
    except Exception:
        log("\nIMPLEMENTATION_FAILED; RESTORING ORIGINAL FILES")
        for original in written:
            source = backup / original.name
            shutil.copy2(source, original)
        for original, expected in EXPECTED.items():
            restored = digest(original)
            log(f"RESTORED {original.name} SHA256={restored}")
            if restored != expected:
                log(f"ROLLBACK_HASH_MISMATCH {original.name}")
        raise

except Exception as exc:
    log(f"\nERROR={type(exc).__name__}: {exc}")
    log(traceback.format_exc())
    log("IMPLEMENTATION_STATUS=FAILED")
finally:
    OUT.write_text("\n".join(report) + "\n", encoding="utf-8")

print(f"REPORT={OUT}")
print(f"REPORT_BYTES={OUT.stat().st_size}")
print(report[-30:] if report else "NO_REPORT_CONTENT")
if not any("IMPLEMENTATION_STATUS=SUCCESS" in x for x in report):
    sys.exit(1)