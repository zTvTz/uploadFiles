from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import ast
import traceback

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(sys.argv[1])
REPORT = Path(sys.argv[2])

BASELINES = {
    "src/rigby2d_agent/execution_controller.py":
        "7437574d4471d8a851ef4a9810700cde9a67fdde0533f400cd2e55396da82aaa",
    "src/rigby2d_agent/model_escalation_handoff.py":
        "cf6ff232dab93872e9556caded6c93d4e3f79b77410728af41c8ed35634b91e1",
    "src/rigby2d_agent/model_escalation_session.py":
        "030a0f0ff00f4655c67de19307ab676e8f07ea793286cd4f8ad4486206bde159",
    "tests/test_execution_controller.py":
        "e09e4cd110d683f7c65bd8b11dd12fe10e5ffa3db5a5bbdfd6b1eb191a9c3f7a",
    "tests/test_model_escalation_handoff.py":
        "0cbda22f109603447de4d2f1ac14ae2c13a4b4584cb1ebf10ebcbf0491de3444",
    "src/rigby2d_agent/task_state.py":
        "315eaea3ca300e72a214780c7096af1063d4c8e7b8c73ebc303bd7669ba24b09",
}

TARGETS = [
    "src/rigby2d_agent/execution_controller.py",
    "tests/test_execution_controller.py",
]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(command, cwd=ROOT):
    result = subprocess.run(
        command, cwd=str(cwd), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return result.returncode, result.stdout

def write_preserving_newlines(path, text, newline):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text.replace("\n", newline))

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one anchor, found {count}"
        )
    return text.replace(old, new, 1)

def patch_controller(path):
    raw = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")

    # Insert completed-step reconciliation before the first-incomplete
    # check. This branch never restores a model session or runs a tool loop.
    pattern = re.compile(
        r"        step, record = candidates\[0\]\n"
        r".*?"
        r"        if escalation_session is None:",
        re.S,
    )

    replacement = '''        step, record = candidates[0]
        source_revision = record.source_task_revision
        if (
            isinstance(source_revision, bool)
            or not isinstance(source_revision, int)
            or source_revision < 0
            or source_revision > state.revision
        ):
            raise ExecutionControllerError(
                "Handoff source revision is inconsistent with the persisted task."
            )

        step_state = state_steps[step.step_id]

        # A previous worker may have durably completed the TaskState step
        # but failed before terminally completing the handoff record.
        # Reconcile that split outcome without restoring a model session,
        # creating an execution loop, or replaying MCP side effects.
        if step_state.get("status") == "completed":
            evidence = step_state.get("evidence")
            if not isinstance(evidence, dict):
                raise ExecutionControllerError(
                    "Completed step has no valid persisted completion evidence."
                )

            expected_evidence = {}
            for field in (
                "tool_calls",
                "tool_calls_succeeded",
                "tool_calls_failed",
            ):
                value = step_state.get(field)
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < 0
                    or evidence.get(field) != value
                ):
                    raise ExecutionControllerError(
                        "Completed step evidence does not match persisted counters."
                    )
                expected_evidence[field] = value

            claim_id = uuid.uuid4().hex
            common = {
                "task_id": task_id,
                "step_id": step.step_id,
                "plan_revision": plan.revision,
                "expected_revision": record.revision,
                "claim_id": claim_id,
            }

            if record.status == "pending":
                claimed = self.handoff_store.claim(**common)
            elif record.status == "claimed":
                if (
                    record.schema_version != "1.1"
                    or record.claim_expires_at is None
                ):
                    raise ExecutionControllerError(
                        "Legacy claimed handoff requires manual intervention."
                    )
                # The store rejects an unexpired lease and atomically
                # advances the fencing token when reclaiming an expired one.
                claimed = self.handoff_store.reclaim_expired(**common)
            else:
                return None

            self.handoff_store.complete(
                task_id=claimed.task_id,
                step_id=claimed.step_id,
                plan_revision=claimed.plan_revision,
                expected_revision=claimed.revision,
                claim_id=claimed.claim_id,
                fencing_token=claimed.fencing_token,
            )
            return None

        first_incomplete = next(
            (
                item for item in plan.steps
                if state_steps[item.step_id]["status"] != "completed"
            ),
            None,
        )
        if first_incomplete is None or first_incomplete.step_id != step.step_id:
            raise ExecutionControllerError(
                "Active escalation handoff does not match the first incomplete plan step."
            )

        if escalation_session is None:'''

    text, count = pattern.subn(replacement, text, count=1)
    if count != 1:
        raise RuntimeError(
            f"Controller recovery insertion anchor count was {count}, expected 1."
        )

    # If TaskState is already completed but handoff completion failed,
    # keep the step completed and permit a fresh manual recovery authorization.
    old = '''                if latest.status == "executing":
                    latest = self.task_state_store.transition_task(
                        task_id,
                        "blocked",
                        execution_status="resume_step_failed",
                        expected_revision=latest.revision,
                    )'''
    new = '''                if latest.status == "executing":
                    latest = self.task_state_store.transition_task(
                        task_id,
                        "blocked",
                        execution_status=(
                            "interrupted_recovery_required"
                            if (
                                current["status"] == "completed"
                                and restored_handoff is not None
                                and restored_handoff.step_id == step.step_id
                            )
                            else "resume_step_failed"
                        ),
                        expected_revision=latest.revision,
                    )'''
    text = replace_once(
        text, old, new,
        "exception-handler completed-step recovery status"
    )

    ast.parse(text)
    write_preserving_newlines(path, text, newline)

def append_tests(path):
    raw = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")

    marker = "def test_c3_lease_renewal_failure_cancels_and_preserves_claim("
    if text.count(marker) != 1:
        raise RuntimeError("C3 test insertion marker is not unique.")

    tests = '''

def test_v33d_handoff_completion_failure_requires_manual_reauthorization(
    tmp_path, monkeypatch
):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import ModelEscalationHandoffStore

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoffs = ModelEscalationHandoffStore(
        tmp_path / "handoffs", lease_seconds=5
    )
    request = ModelEscalationRequest(
        reason="Local execution requires continuation.",
        unresolved_problem="The handoff terminal write may fail.",
        attempted_approaches=("Local execution was attempted.",),
        remaining_objective="Complete the second step.",
        context_summary="The first step is already complete.",
    )
    handoffs.create(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
        source_task_revision=state.revision,
        request=request,
        phase="execution",
    )

    def fail_complete(**kwargs):
        raise OSError("injected handoff completion failure")

    monkeypatch.setattr(handoffs, "complete", fail_complete)

    class ImmediateLoop:
        def __init__(self, options):
            self.options = options

        async def run(self, task, system_prompt):
            marker = object()
            await self.options["event_callback"]("started", marker)
            await self.options["event_callback"]("succeeded", marker)
            return FakeResult()

    instance, _ = controller(
        factory=lambda **options: ImmediateLoop(options),
        task_state_store=store,
        handoff_store=handoffs,
    )
    _install_c3_restorable_session(instance)

    report = run(instance.resume(task_id))
    persisted = store.load(task_id)
    second = next(item for item in persisted.steps if item["step_id"] == "second")
    handoff = handoffs.load(
        task_id=task_id, step_id="second", plan_revision=plan.revision
    )

    assert report.status == "blocked"
    assert second["status"] == "completed"
    assert persisted.status == "blocked"
    assert persisted.execution_status == "interrupted_recovery_required"
    assert handoff.status == "claimed"

    # A fresh human authorization is possible, but it authorizes no
    # already-completed step.
    reauthorized = store.authorize_interrupted_task_resume(
        task_id,
        expected_revision=persisted.revision,
        reviewer_rationale="Verified the completed step and reviewed recovery.",
        acknowledge_possible_duplicate_side_effects=True,
    )
    assert reauthorized.status == "executing"
    assert reauthorized.execution_status == "manual_resume_authorized"


def test_v33d_completed_step_handoff_is_reconciled_without_replay(tmp_path):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import ModelEscalationHandoffStore

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoffs = ModelEscalationHandoffStore(
        tmp_path / "handoffs", lease_seconds=5
    )
    request = ModelEscalationRequest(
        reason="A completed step has an unfinished handoff record.",
        unresolved_problem="The prior process stopped after TaskState persistence.",
        attempted_approaches=("The step completion was durably recorded.",),
        remaining_objective="Continue with the next incomplete step.",
        context_summary="The first step must not be replayed.",
    )
    handoffs.create(
        task_id=task_id,
        step_id="first",
        plan_revision=plan.revision,
        source_task_revision=state.revision,
        request=request,
        phase="execution",
    )

    loop_calls = []

    class CountingLoop:
        def __init__(self, options):
            self.options = options

        async def run(self, task, system_prompt):
            loop_calls.append(system_prompt)
            marker = object()
            await self.options["event_callback"]("started", marker)
            await self.options["event_callback"]("succeeded", marker)
            return FakeResult()

    instance, _ = controller(
        factory=lambda **options: CountingLoop(options),
        task_state_store=store,
        handoff_store=handoffs,
    )
    session = _install_c3_restorable_session(instance)

    report = run(instance.resume(task_id))
    persisted_handoff = handoffs.load(
        task_id=task_id, step_id="first", plan_revision=plan.revision
    )

    assert report.status == "needs_review"
    assert persisted_handoff.status == "completed"
    assert persisted_handoff.fencing_token == 1
    assert session.escalated is False

    # Exactly one loop invocation is expected: the second, incomplete step.
    # The completed first step is reconciled without a loop invocation.
    assert len(loop_calls) == 1
    final_state = store.load(task_id)
    first = next(item for item in final_state.steps if item["step_id"] == "first")
    assert first["status"] == "completed"
'''

    text += tests
    ast.parse(text)
    write_preserving_newlines(path, text, newline)

def main():
    lines = []
    backup = None
    modified = False
    rollback_ok = False

    def log(value=""):
        lines.append(str(value))

    try:
        log("V3.3-D PATCH RUN")
        log(f"PROJECT={ROOT}")
        log(f"TIME={time.strftime('%Y-%m-%d %H:%M:%S')}")

        # Verify all six inspected source files before touching anything.
        for relative, expected in BASELINES.items():
            path = ROOT / relative
            actual = sha(path)
            log(f"BASELINE {relative} {actual}")
            if actual != expected:
                raise RuntimeError(
                    f"Baseline mismatch: {relative}; expected {expected}, got {actual}"
                )

        backup = ROOT / "backups" / (
            "v33d-recovery-reconciliation-" + time.strftime("%Y%m%d-%H%M%S")
        )
        if backup.exists():
            raise RuntimeError(f"Backup path already exists: {backup}")

        for relative in TARGETS:
            source = ROOT / relative
            destination = backup / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

        log(f"BACKUP={backup}")

        patch_controller(ROOT / TARGETS[0])
        append_tests(ROOT / TARGETS[1])
        modified = True

        # Confirm the two read-only control files did not change.
        for relative in (
            "src/rigby2d_agent/model_escalation_handoff.py",
            "src/rigby2d_agent/model_escalation_session.py",
            "src/rigby2d_agent/task_state.py",
            "tests/test_model_escalation_handoff.py",
        ):
            actual = sha(ROOT / relative)
            if actual != BASELINES[relative]:
                raise RuntimeError(f"Read-only control file changed: {relative}")

        compile_cmd = [
            sys.executable, "-m", "compileall", "-q",
            "src/rigby2d_agent/execution_controller.py",
            "tests/test_execution_controller.py",
        ]
        code, output = run(compile_cmd)
        log("COMPILEALL")
        log(output)
        log(f"COMPILEALL_EXIT={code}")
        if code != 0:
            raise RuntimeError("compileall failed")

        targeted = [
            sys.executable, "-m", "pytest", "-q",
            "tests/test_execution_controller.py",
            "tests/test_model_escalation_handoff.py",
        ]
        code, output = run(targeted)
        log("TARGETED TESTS")
        log(output)
        log(f"TARGETED_EXIT={code}")
        if code != 0:
            raise RuntimeError("Targeted tests failed")

        full = [sys.executable, "-m", "pytest", "-q"]
        code, output = run(full)
        log("FULL TEST SUITE")
        log(output)
        log(f"FULL_EXIT={code}")
        if code != 0:
            raise RuntimeError("Full test suite failed")

        diff = [
            "git", "diff", "--check", "--",
            *TARGETS,
        ]
        code, output = run(diff)
        log("TARGETED GIT DIFF CHECK")
        log(output)
        log(f"DIFF_CHECK_EXIT={code}")
        if code != 0:
            raise RuntimeError("git diff --check failed for patched files")

        for relative in BASELINES:
            log(f"FINAL_SHA256 {relative} {sha(ROOT / relative)}")

        log("PATCH_RESULT=PASS")
        log("AUTO_ROLLBACK=NO")
        log("UNRELATED_FILES=UNCHANGED")
        log("GIT_INDEX=NOT_TOUCHED")

    except Exception as exc:
        log("PATCH_RESULT=FAIL")
        log(f"ERROR={type(exc).__name__}: {exc}")
        log(traceback.format_exc())

        if backup is not None and backup.exists():
            try:
                for relative in TARGETS:
                    source = backup / relative
                    destination = ROOT / relative
                    if source.is_file():
                        shutil.copy2(source, destination)

                rollback_ok = all(
                    sha(ROOT / relative) == BASELINES[relative]
                    for relative in TARGETS
                )
                log(f"AUTO_ROLLBACK={'PASS' if rollback_ok else 'FAILED'}")
            except Exception:
                log("AUTO_ROLLBACK=FAILED")
                log(traceback.format_exc())
        else:
            log("AUTO_ROLLBACK=NOT_REQUIRED")

        if not rollback_ok and modified:
            log("CRITICAL: rollback verification did not pass.")

    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"REPORT={REPORT}")
    print(f"REPORT_SHA256={sha(REPORT)}")

    if any(item == "PATCH_RESULT=FAIL" for item in lines):
        sys.exit(1)

if __name__ == "__main__":
    main()
